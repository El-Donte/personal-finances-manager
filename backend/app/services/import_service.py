import codecs
import csv
import hashlib
import io
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy.orm import Session

from app.core.decimal_utils import quantize_money
from app.core.enums import ImportBatchStatus, ImportRowStatus, OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem, NotFoundError
from app.core.utils import normalize_comment, resolve_amount
from app.models.import_data import ImportBatch, ImportRow
from app.models.operation import FinancialOperation
from app.repositories.import_repo import ImportRepository
from app.schemas.dto.account import AccountRead
from app.schemas.dto.category import CategoryRead
from app.schemas.dto.import_data import (
    ImportBatchRead,
    ImportBatchUploadResponse,
    ImportColumnMapping,
    ImportCommitResponse,
    ImportMappingRequest,
    ImportMappingResponse,
    ImportPreviewFilter,
    ImportPreviewResponse,
    ImportRowRead,
    ImportStatusSummary,
)
from app.services.account_service import AccountService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService

logger = logging.getLogger(__name__)

ALLOWED_CSV_EXTENSIONS = frozenset({".csv"})
ALLOWED_CSV_CONTENT_TYPES = frozenset(
    {
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    }
)
SUPPORTED_DELIMITERS = (",", ";")
MAX_CSV_FILE_SIZE_BYTES = 10 * 1024 * 1024
MAX_FILENAME_LENGTH = 255
_DELIMITER_SAMPLE_ROWS = 10
_MAPPABLE_BATCH_STATUSES = frozenset(
    {
        ImportBatchStatus.UPLOADED.value,
        ImportBatchStatus.MAPPED.value,
        ImportBatchStatus.PREVIEWED.value,
    }
)
_SUPPORTED_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y")
_OPERATION_TYPE_ALIASES: dict[str, OperationType] = {
    OperationType.INCOME.value: OperationType.INCOME,
    OperationType.EXPENSE.value: OperationType.EXPENSE,
    "доход": OperationType.INCOME,
    "расход": OperationType.EXPENSE,
}
_EN_THOUSANDS_DECIMAL_RE = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_RU_DOT_THOUSANDS_DECIMAL_RE = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$")
_EN_THOUSANDS_INT_RE = re.compile(r"^[+-]?\d{1,3}(,\d{3})+$")


def _file_error(code: str, message: str) -> BusinessRuleError:
    return BusinessRuleError(
        code=code,
        message=message,
        details=[ErrorDetailItem(field="file", message=message)],
    )


def _is_blank_row(row: list[str]) -> bool:
    return not row or all(not cell.strip() for cell in row)


def validate_csv_file(
    filename: str | None,
    content_type: str | None,
    content: bytes,
) -> str:
    if not filename or not filename.strip():
        raise _file_error("INVALID_FILE_FORMAT", "Поддерживаются только файлы формата CSV.")

    sanitized_name = PurePosixPath(filename.strip().replace("\\", "/")).name.strip()
    if (
        not sanitized_name
        or PurePosixPath(sanitized_name).suffix.lower() not in ALLOWED_CSV_EXTENSIONS
    ):
        raise _file_error("INVALID_FILE_FORMAT", "Поддерживаются только файлы формата CSV.")

    if len(sanitized_name) > MAX_FILENAME_LENGTH:
        raise _file_error(
            "INVALID_FILE_NAME",
            f"Имя файла не должно превышать {MAX_FILENAME_LENGTH} символов.",
        )

    if content_type:
        normalized_type = content_type.split(";", 1)[0].strip().lower()
        if normalized_type and normalized_type not in ALLOWED_CSV_CONTENT_TYPES:
            raise _file_error(
                "INVALID_FILE_FORMAT",
                "Недопустимый MIME-тип файла. Ожидается CSV.",
            )

    if len(content) > MAX_CSV_FILE_SIZE_BYTES:
        max_mb = MAX_CSV_FILE_SIZE_BYTES // (1024 * 1024)
        raise _file_error(
            "FILE_TOO_LARGE",
            f"Размер файла превышает максимально допустимый лимит ({max_mb} МБ).",
        )

    if not content:
        raise _file_error("EMPTY_CSV_FILE", "CSV-файл пуст.")

    if b"\x00" in content:
        raise _file_error(
            "INVALID_FILE_FORMAT",
            "Файл содержит бинарные данные и не является корректным CSV.",
        )

    return sanitized_name


def decode_csv_bytes(content: bytes) -> tuple[str, str]:
    encoding = "utf-8-sig" if content.startswith(codecs.BOM_UTF8) else "utf-8"
    try:
        text = content.decode(encoding)
    except UnicodeDecodeError as exc:
        raise _file_error(
            "INVALID_CSV_ENCODING",
            "Не удалось прочитать файл. Поддерживаются только кодировки UTF-8 и UTF-8-SIG.",
        ) from exc

    if not text.strip():
        raise _file_error("EMPTY_CSV_FILE", "CSV-файл пуст.")

    return text, encoding


def detect_csv_delimiter(text: str) -> str:
    best_delimiter: str | None = None
    best_score: tuple[int, int] = (0, 0)

    for delimiter in SUPPORTED_DELIMITERS:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        sample_rows: list[list[str]] = []
        for row in reader:
            if _is_blank_row(row):
                continue
            sample_rows.append(row)
            if len(sample_rows) >= _DELIMITER_SAMPLE_ROWS:
                break

        if not sample_rows:
            continue

        header_len = len(sample_rows[0])
        if header_len <= 1:
            continue

        consistent_rows = sum(1 for row in sample_rows[1:] if len(row) == header_len)
        score = (consistent_rows, header_len)
        if score > best_score:
            best_score = score
            best_delimiter = delimiter

    if best_delimiter is None:
        raise _file_error(
            "INVALID_CSV_DELIMITER",
            "Не удалось определить разделитель CSV. Поддерживаются только ',' и ';'.",
        )

    return best_delimiter


def parse_csv_content(text: str, delimiter: str) -> tuple[list[str], list[dict[str, Any]]]:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    rows: list[list[str]] = []
    try:
        for row in reader:
            if not _is_blank_row(row):
                rows.append(row)
    except csv.Error as exc:
        raise _file_error(
            "INVALID_CSV_FORMAT",
            "Некорректный формат CSV-файла. Проверьте кавычки и разделители.",
        ) from exc

    if not rows:
        raise _file_error("EMPTY_CSV_FILE", "CSV-файл пуст.")

    headers = [cell.strip() for cell in rows[0]]
    if any(not header for header in headers):
        raise _file_error(
            "INVALID_CSV_HEADER",
            "Заголовок CSV-файла содержит пустые названия колонок.",
        )

    seen: set[str] = set()
    duplicates: list[str] = []
    for header in headers:
        if header in seen and header not in duplicates:
            duplicates.append(header)
        seen.add(header)
    if duplicates:
        raise _file_error(
            "INVALID_CSV_HEADER",
            f"Заголовок CSV-файла содержит повторяющиеся колонки: {', '.join(duplicates)}.",
        )

    data_rows = rows[1:]
    if not data_rows:
        raise _file_error("EMPTY_CSV_FILE", "CSV-файл не содержит строк с данными.")

    raw_rows: list[dict[str, Any]] = []
    header_count = len(headers)
    for row in data_rows:
        raw_data: dict[str, Any] = {
            header: (row[idx] if idx < len(row) else "")
            for idx, header in enumerate(headers)
        }
        if len(row) > header_count:
            raw_data["_extra"] = row[header_count:]
        raw_rows.append(raw_data)

    return headers, raw_rows


def compute_duplicate_hash(
    account_id: int,
    operation_type: OperationType,
    amount: Decimal,
    operation_date: date,
) -> str:
    normalized_amount = f"{quantize_money(amount):.2f}"
    payload = (
        f"{account_id}|{operation_type.value}"
        f"|{normalized_amount}|{operation_date.isoformat()}"
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def parse_csv_date(raw_date: str) -> date:
    cleaned = raw_date.strip()
    if not cleaned:
        raise ValueError("Дата не указана")

    for fmt in _SUPPORTED_DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue

    raise ValueError(
        f"Некорректная дата «{cleaned}». "
        "Ожидается формат ГГГГ-ММ-ДД, ДД.ММ.ГГГГ или ДД/ММ/ГГГГ."
    )


def parse_csv_operation_type(raw_type: str) -> OperationType:
    cleaned = raw_type.strip().lower()
    op_type = _OPERATION_TYPE_ALIASES.get(cleaned)
    if op_type is None:
        raise ValueError(
            f"Некорректный тип операции «{cleaned}». "
            "Ожидается income/expense или доход/расход."
        )
    return op_type


def parse_csv_amount(raw_amount: str) -> Decimal:
    cleaned = raw_amount.replace(" ", "").replace("\xa0", "").strip()
    if not cleaned:
        raise ValueError("Сумма не указана.")

    has_comma = "," in cleaned
    has_dot = "." in cleaned

    if has_comma and has_dot:
        if cleaned.rfind(",") < cleaned.rfind("."):
            if not _EN_THOUSANDS_DECIMAL_RE.match(cleaned):
                raise InvalidOperation(f"Invalid amount grouping: {cleaned}")
            normalized = cleaned.replace(",", "")
        else:
            if not _RU_DOT_THOUSANDS_DECIMAL_RE.match(cleaned):
                raise InvalidOperation(f"Invalid amount grouping: {cleaned}")
            normalized = cleaned.replace(".", "").replace(",", ".")
    elif has_comma:
        if cleaned.count(",") > 1:
            if not _EN_THOUSANDS_INT_RE.match(cleaned):
                raise InvalidOperation(f"Invalid amount grouping: {cleaned}")
            normalized = cleaned.replace(",", "")
        else:
            normalized = cleaned.replace(",", ".")
    else:
        normalized = cleaned

    return Decimal(normalized)

class ImportService:
    def __init__(
        self,
        db: Session,
        repo: ImportRepository,
        account_service: AccountService,
        category_service: CategoryService,
        budget_service: BudgetService,
    ) -> None:
        self.db = db
        self.repo = repo
        self.account_service = account_service
        self.category_service = category_service
        self.budget_service = budget_service

    def upload_csv(
        self,
        *,
        filename: str | None,
        content_type: str | None,
        content: bytes,
    ) -> ImportBatchUploadResponse:
        sanitized_name = validate_csv_file(filename, content_type, content)
        text, encoding = decode_csv_bytes(content)
        delimiter = detect_csv_delimiter(text)
        headers, raw_rows = parse_csv_content(text, delimiter)

        batch = ImportBatch(
            file_name=sanitized_name,
            file_format="csv",
            encoding=encoding,
            delimiter=delimiter,
            column_mapping=None,
            import_status=ImportBatchStatus.UPLOADED.value,
        )

        try:
            self.repo.add_batch(batch)
            self.db.flush()

            import_rows = [
                ImportRow(
                    import_batch_id=batch.id,
                    row_number=row_number,
                    raw_data=raw_data,
                    row_status=ImportRowStatus.PENDING.value,
                )
                for row_number, raw_data in enumerate(raw_rows, start=1)
            ]
            self.repo.add_rows(import_rows)
            self.db.commit()
            self.db.refresh(batch)
        except Exception:
            self.db.rollback()
            raise

        return ImportBatchUploadResponse(
            id=batch.id,
            file_name=batch.file_name,
            file_format=batch.file_format,
            import_status=ImportBatchStatus(batch.import_status),
            encoding=encoding,
            delimiter=delimiter,
            columns=headers,
            total_rows=len(import_rows),
            created_at=batch.created_at,
        )

    def _get_existing_batch(self, batch_id: int) -> ImportBatch:
        batch = self.repo.get_batch_by_id(batch_id)
        if batch is None:
            raise NotFoundError(
                code="IMPORT_BATCH_NOT_FOUND",
                message=f"Пакет импорта с идентификатором {batch_id} не найден.",
            )
        return batch

    def _build_summary(self, batch_id: int) -> tuple[ImportStatusSummary, dict[str, int]]:
        counts = self.repo.get_row_status_counts(batch_id)
        summary = ImportStatusSummary(
            total_rows=sum(counts.values()),
            **counts,
        )
        return summary, counts

    def _build_reference_lookups(
        self,
        account_mapping: dict[str, int],
        category_mapping: dict[str, int],
        *,
        strict: bool,
    ) -> tuple[dict[str, AccountRead], dict[str, CategoryRead], dict[str, int]]:
        all_categories = self.category_service.list_categories(only_active=False)
        categories_by_id = {cat.id: cat for cat in all_categories}
        if strict:
            for category_id in category_mapping.values():
                category = categories_by_id.get(category_id)
                if category is None:
                    raise NotFoundError(
                        code="CATEGORY_NOT_FOUND",
                        message=f"Категория с идентификатором {category_id} не найдена.",
                    )
                if not category.is_effectively_active:
                    raise BusinessRuleError(
                        code="CATEGORY_INACTIVE",
                        message=(
                            f"Категория «{category.name}» "
                            "(или её родительская категория) деактивирована."
                        ),
                    )

        all_accounts = self.account_service.list_accounts(is_archived=None)
        accounts_by_id = {acc.id: acc for acc in all_accounts}
        if strict:
            for account_id in account_mapping.values():
                account = accounts_by_id.get(account_id)
                if account is None:
                    raise NotFoundError(
                        code="ACCOUNT_NOT_FOUND",
                        message=f"Счёт с идентификатором {account_id} не найден.",
                    )
                if account.is_archived:
                    raise BusinessRuleError(
                        code="ACCOUNT_ARCHIVED",
                        message=(
                            f"Счёт «{account.name}» находится в архиве "
                            "и недоступен для новых операций."
                        ),
                    )

        active_accounts = [acc for acc in all_accounts if not acc.is_archived]
        account_lookup = {acc.name.strip().lower(): acc for acc in active_accounts}
        for raw_name, account_id in account_mapping.items():
            account = accounts_by_id.get(account_id)
            if account is not None and not account.is_archived:
                account_lookup[raw_name.lower()] = account

        active_categories = [cat for cat in all_categories if cat.is_effectively_active]
        active_category_counts: dict[str, int] = {}
        for cat in active_categories:
            lowered = cat.name.strip().lower()
            active_category_counts[lowered] = active_category_counts.get(lowered, 0) + 1

        category_lookup: dict[str, CategoryRead] = {
            cat.name.strip().lower(): cat
            for cat in active_categories
            if active_category_counts.get(cat.name.strip().lower(), 0) == 1
        }
        for raw_name, category_id in category_mapping.items():
            category = categories_by_id.get(category_id)
            if category is not None and category.is_effectively_active:
                category_lookup[raw_name.lower()] = category

        return account_lookup, category_lookup, active_category_counts

    def _load_existing_hashes(
        self,
        candidates: list[tuple[ImportRow, int, str]],
    ) -> set[str]:
        if not candidates:
            return set()
        account_ids = {account_id for _, account_id, _ in candidates}
        dates = [row.parsed_date for row, _, _ in candidates if row.parsed_date is not None]
        duplicated_keys = self.repo.get_operation_duplicate_keys(
            account_ids, min(dates), max(dates)
        )
        return {
            compute_duplicate_hash(
                account_id=acc_id,
                operation_type=OperationType(op_type),
                amount=amount,
                operation_date=op_date,
            )
            for acc_id, op_type, amount, op_date in duplicated_keys
        }

    def _get_mappable_batch(self, batch_id: int) -> ImportBatch:
        batch = self._get_existing_batch(batch_id)
        if batch.import_status not in _MAPPABLE_BATCH_STATUSES:
            raise BusinessRuleError(
                code="IMPORT_BATCH_ALREADY_PROCESSED",
                message=(
                    "Нельзя изменить сопоставление колонок для уже обработанного пакета импорта."
                ),
            )
        return batch

    def _get_batch_and_rows(self, batch_id: int) -> tuple[ImportBatch, list[ImportRow]]:
        batch = self._get_mappable_batch(batch_id)
        rows = self.repo.get_rows_by_batch(batch_id)
        if not rows:
            raise BusinessRuleError(
                code="EMPTY_CSV_FILE",
                message="Пакет импорта не содержит строк с данными.",
            )

        return batch, rows

    def _check_candidates(self, candidates: list[tuple[ImportRow, int, str]]) -> None:
        existing_hashes = self._load_existing_hashes(candidates)

        seen_in_file: set[str] = set()
        for row, _account_id, row_hash in candidates:
            if row_hash in existing_hashes:
                row.row_status = ImportRowStatus.DUPLICATE.value
                row.error_message = "Похожая операция уже существует в журнале."
            elif row_hash in seen_in_file:
                row.row_status = ImportRowStatus.DUPLICATE.value
                row.error_message = "Дубликат строки внутри CSV-файла."
            else:
                row.row_status = ImportRowStatus.VALID.value
                seen_in_file.add(row_hash)

    @staticmethod
    def _validate_mapped_columns(
        available_columns: set[str],
        column_mapping: ImportColumnMapping,
    ) -> None:
        field_pairs: list[tuple[str, str]] = [
            ("date", column_mapping.date),
            ("amount", column_mapping.amount),
            ("operation_type", column_mapping.operation_type),
            ("account", column_mapping.account),
            ("category", column_mapping.category),
        ]
        if column_mapping.comment is not None:
            field_pairs.append(("comment", column_mapping.comment))

        missing_details = [
            ErrorDetailItem(
                field=f"column_mapping.{field_name}",
                message=f"Колонка «{column_name}» не найдена в CSV-файле.",
            )
            for field_name, column_name in field_pairs
            if column_name not in available_columns
        ]
        if missing_details:
            raise BusinessRuleError(
                code="INVALID_COLUMN_MAPPING",
                message="Указанные колонки не найдены в загруженном CSV-файле.",
                details=missing_details,
            )

    @staticmethod
    def _find_unmatched_values(
        rows: list[ImportRow],
        column_name: str,
        known_lower_names: set[str],
    ) -> list[str]:
        seen_lower: set[str] = set()
        unmatched: list[str] = []
        for row in rows:
            raw_value = row.raw_data.get(column_name, "")
            if not isinstance(raw_value, str):
                continue
            cleaned = raw_value.strip()
            if not cleaned:
                continue
            lowered = cleaned.lower()
            if lowered in seen_lower:
                continue
            seen_lower.add(lowered)
            if lowered not in known_lower_names:
                unmatched.append(cleaned)
        return unmatched

    @staticmethod
    def _reset_row_validation_state(rows: list[ImportRow]) -> None:
        for row in rows:
            row.parsed_amount = None
            row.parsed_date = None
            row.parsed_type = None
            row.parsed_account_name = None
            row.parsed_category_name = None
            row.duplicate_hash = None
            row.row_status = ImportRowStatus.PENDING.value
            row.error_message = None

    def map_csv(self, batch_id: int, data: ImportMappingRequest) -> ImportMappingResponse:
        batch, rows = self._get_batch_and_rows(batch_id)

        available_columns = {key for key in rows[0].raw_data if key != "_extra"}
        self._validate_mapped_columns(available_columns, data.column_mapping)

        account_lookup, category_lookup, active_category_counts = self._build_reference_lookups(
            data.account_mapping,
            data.category_mapping,
            strict=True,
        )

        unmatched_accounts = self._find_unmatched_values(
            rows, data.column_mapping.account, set(account_lookup)
        )
        unmatched_categories = self._find_unmatched_values(
            rows, data.column_mapping.category, set(category_lookup)
        )

        self._reset_row_validation_state(rows)

        candidates: list[tuple[ImportRow, int, str]] = []
        for row in rows:
            errors: list[str] = []

            try:
                row.parsed_date = parse_csv_date(
                    str(row.raw_data.get(data.column_mapping.date, ""))
                )
            except ValueError as exc:
                row.parsed_date = None
                errors.append(str(exc))

            try:
                parsed_op_type = parse_csv_operation_type(
                    str(row.raw_data.get(data.column_mapping.operation_type, ""))
                )
                row.parsed_type = parsed_op_type.value
            except ValueError as exc:
                row.parsed_type = None
                errors.append(str(exc))

            raw_amount = str(row.raw_data.get(data.column_mapping.amount, ""))
            if not raw_amount.replace(" ", "").replace("\xa0", "").strip():
                row.parsed_amount = None
                errors.append("Сумма не указана.")
            else:
                try:
                    row.parsed_amount = resolve_amount(
                        parse_csv_amount(raw_amount),
                        allow_expression=False,
                    )
                except (InvalidOperation, ValueError, BusinessRuleError) as exc:
                    row.parsed_amount = None
                    errors.append(
                        exc.message
                        if isinstance(exc, BusinessRuleError)
                        else f"Некорректная сумма «{raw_amount.strip()}»."
                    )

            if "_extra" in row.raw_data:
                errors.append("Ошибка лишних колонок в строке")

            raw_account = str(row.raw_data.get(data.column_mapping.account, "")).strip()
            account = account_lookup.get(raw_account.lower()) if raw_account else None

            if not raw_account:
                errors.append("Счет не указан")
            elif account is None:
                errors.append(f"Счёт «{raw_account}» не сопоставлен ни с одним активным счётом.")
            else:
                row.parsed_account_name = account.name

            raw_category = str(row.raw_data.get(data.column_mapping.category, "")).strip()
            category = category_lookup.get(raw_category.lower()) if raw_category else None

            if not raw_category:
                errors.append("Категория не указана")
            elif category is None:
                if active_category_counts.get(raw_category.lower(), 0) > 1:
                    errors.append(
                        f"Категория «{raw_category}» неоднозначна — укажите её вручную."
                    )
                else:
                    errors.append(
                        f"Категория «{raw_category}» не сопоставлена "
                        "ни с одной активной категорией."
                    )
            else:
                row.parsed_category_name = category.name
                if row.parsed_type is not None and category.category_type.value != row.parsed_type:
                    errors.append(
                        f"Тип категории «{category.name}» не совпадает с типом операции."
                    )

            if errors:
                row.row_status = ImportRowStatus.ERROR.value
                row.error_message = "; ".join(errors)
            else:
                assert account is not None
                assert row.parsed_type is not None
                assert row.parsed_amount is not None
                assert row.parsed_date is not None
                row_hash = compute_duplicate_hash(
                    account.id,
                    OperationType(row.parsed_type),
                    row.parsed_amount,
                    row.parsed_date,
                )
                row.duplicate_hash = row_hash
                candidates.append((row, account.id, row_hash))

        if candidates:
            self._check_candidates(candidates)

        batch.column_mapping = {
            "columns": data.column_mapping.model_dump(),
            "accounts": data.account_mapping,
            "categories": data.category_mapping,
        }
        batch.import_status = ImportBatchStatus.PREVIEWED.value

        try:
            self.db.commit()
            self.db.refresh(batch)
        except Exception:
            self.db.rollback()
            raise

        return ImportMappingResponse(
            id=batch.id,
            file_name=batch.file_name,
            import_status=ImportBatchStatus(batch.import_status),
            column_mapping=data.column_mapping,
            account_mapping=data.account_mapping,
            category_mapping=data.category_mapping,
            total_rows=len(rows),
            unmatched_accounts=unmatched_accounts,
            unmatched_categories=unmatched_categories,
        )

    def preview_batch(self, batch_id: int, filters: ImportPreviewFilter) -> ImportPreviewResponse:
        batch = self._get_existing_batch(batch_id)
        summary, counts = self._build_summary(batch_id)
        total = (
            summary.total_rows
            if filters.row_status is None
            else counts.get(filters.row_status.value, 0)
        )
        rows = self.repo.list_rows(batch_id, filters)

        return ImportPreviewResponse(
            id=batch.id,
            file_name=batch.file_name,
            import_status=ImportBatchStatus(batch.import_status),
            summary=summary,
            total=total,
            limit=filters.limit,
            offset=filters.offset,
            rows=[ImportRowRead.model_validate(row) for row in rows],
        )

    def get_batch(self, batch_id: int) -> ImportBatchRead:
        batch = self._get_existing_batch(batch_id)
        summary, _ = self._build_summary(batch_id)
        return ImportBatchRead(
            id=batch.id,
            file_name=batch.file_name,
            file_format=batch.file_format,
            encoding=batch.encoding,
            delimiter=batch.delimiter,
            import_status=ImportBatchStatus(batch.import_status),
            column_mapping=batch.column_mapping,
            summary=summary,
            created_at=batch.created_at,
        )

    def commit_batch(self, batch_id: int) -> ImportCommitResponse:
        batch = self._get_existing_batch(batch_id)
        if batch.import_status not in _MAPPABLE_BATCH_STATUSES:
            raise BusinessRuleError(
                code="IMPORT_BATCH_ALREADY_PROCESSED",
                message="Этот пакет импорта уже был обработан.",
            )
        if batch.import_status != ImportBatchStatus.PREVIEWED.value or batch.column_mapping is None:
            raise BusinessRuleError(
                code="IMPORT_BATCH_NOT_PREVIEWED",
                message="Сначала выполните сопоставление колонок и проверку строк.",
            )

        column_mapping = ImportColumnMapping.model_validate(batch.column_mapping["columns"])
        account_mapping: dict[str, int] = batch.column_mapping.get("accounts", {})
        category_mapping: dict[str, int] = batch.column_mapping.get("categories", {})

        rows = self.repo.get_rows_by_batch(batch_id)
        account_lookup, category_lookup, _ = self._build_reference_lookups(
            account_mapping,
            category_mapping,
            strict=False,
        )

        valid_candidates: list[tuple[ImportRow, AccountRead, CategoryRead, str]] = []
        for row in rows:
            if row.row_status != ImportRowStatus.VALID.value:
                continue

            raw_account = str(row.raw_data.get(column_mapping.account, "")).strip().lower()
            raw_category = str(row.raw_data.get(column_mapping.category, "")).strip().lower()
            account = account_lookup.get(raw_account)
            category = category_lookup.get(raw_category)

            if (
                account is None
                or category is None
                or row.parsed_type is None
                or row.parsed_amount is None
                or row.parsed_date is None
                or category.category_type.value != row.parsed_type
            ):
                row.row_status = ImportRowStatus.ERROR.value
                row.error_message = (
                    "Справочники или данные строки устарели. Повторите сопоставление."
                )
                continue

            row_hash = compute_duplicate_hash(
                account.id,
                OperationType(row.parsed_type),
                row.parsed_amount,
                row.parsed_date,
            )
            row.duplicate_hash = row_hash
            valid_candidates.append((row, account, category, row_hash))

        existing_hashes = self._load_existing_hashes(
            [(row, account.id, row_hash) for row, account, _cat, row_hash in valid_candidates]
        )

        seen_in_commit: set[str] = set()
        affected_budget_pairs: set[tuple[int, date]] = set()

        for row, account, category, row_hash in valid_candidates:
            if row_hash in existing_hashes:
                row.row_status = ImportRowStatus.DUPLICATE.value
                row.error_message = "Похожая операция уже существует в журнале."
                continue
            if row_hash in seen_in_commit:
                row.row_status = ImportRowStatus.DUPLICATE.value
                row.error_message = "Дубликат строки внутри CSV-файла."
                continue

            comment: str | None = None
            if column_mapping.comment is not None:
                raw_comment = row.raw_data.get(column_mapping.comment)
                comment = normalize_comment(str(raw_comment)) if raw_comment is not None else None

            assert row.parsed_type is not None
            assert row.parsed_amount is not None
            assert row.parsed_date is not None

            try:
                with self.db.begin_nested():
                    operation = FinancialOperation(
                        account_id=account.id,
                        category_id=category.id,
                        operation_type=row.parsed_type,
                        amount=row.parsed_amount,
                        operation_date=row.parsed_date,
                        comment=comment,
                    )
                    self.db.add(operation)
                    self.db.flush()
                    row.financial_operation_id = operation.id
                    row.row_status = ImportRowStatus.IMPORTED.value
                    row.error_message = None
            except Exception as exc:
                logger.warning(
                    "Failed to import batch=%s row=%s: %s",
                    batch_id,
                    row.row_number,
                    exc,
                )
                row.financial_operation_id = None
                row.row_status = ImportRowStatus.ERROR.value
                row.error_message = "Не удалось сохранить операцию в журнал."
                continue

            seen_in_commit.add(row_hash)
            if row.parsed_type == OperationType.EXPENSE.value:
                affected_budget_pairs.add((category.id, row.parsed_date))

        try:
            for category_id, op_date in affected_budget_pairs:
                self.budget_service.recalculate_for_operation(category_id, op_date)

            self.db.flush()
            summary, _ = self._build_summary(batch_id)
            if summary.total_rows > 0 and summary.imported == summary.total_rows:
                batch.import_status = ImportBatchStatus.COMPLETED.value
            elif summary.imported > 0:
                batch.import_status = ImportBatchStatus.PARTIAL.value
            else:
                batch.import_status = ImportBatchStatus.FAILED.value

            self.db.commit()
            self.db.refresh(batch)
        except Exception:
            self.db.rollback()
            raise

        return ImportCommitResponse(
            id=batch.id,
            file_name=batch.file_name,
            import_status=ImportBatchStatus(batch.import_status),
            summary=summary,
        )

