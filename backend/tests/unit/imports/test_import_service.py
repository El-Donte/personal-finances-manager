from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import (
    AccountType,
    CategoryType,
    ImportBatchStatus,
    ImportRowStatus,
    OperationType,
    PeriodType,
)
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.import_data import ImportBatch, ImportRow
from app.models.operation import FinancialOperation
from app.repositories.account_repo import AccountRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.import_repo import ImportRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPlanUpsert
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.import_data import (
    ImportColumnMapping,
    ImportMappingRequest,
    ImportPreviewFilter,
)
from app.services.account_service import AccountService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService
from app.services.import_service import (
    MAX_CSV_FILE_SIZE_BYTES,
    ImportService,
    compute_duplicate_hash,
)


def _make_service(db_session: Session) -> ImportService:
    category_service = CategoryService(
        db=db_session,
        repo=CategoryRepository(db_session),
    )
    return ImportService(
        db=db_session,
        repo=ImportRepository(db_session),
        account_service=AccountService(
            db=db_session,
            repo=AccountRepository(db_session),
            operation_repo=OperationRepository(db_session),
        ),
        category_service=category_service,
        budget_service=BudgetService(
            db=db_session,
            repo=BudgetRepository(db_session),
            category_service=category_service,
        ),
    )


def _seed_references(db_session: Session):
    account_service = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    category_service = CategoryService(
        db=db_session,
        repo=CategoryRepository(db_session),
    )
    card = account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    archived = account_service.create_account(
        AccountCreate(name="Старый счёт", account_type=AccountType.CASH)
    )
    account_service.archive_account(archived.id)

    expense = category_service.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )
    income = category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    inactive = category_service.create_category(
        CategoryCreate(name="Архивная категория", category_type=CategoryType.EXPENSE)
    )
    category_service.deactivate_category(inactive.id)
    return card, archived, expense, income, inactive


def test_upload_csv_utf8_comma_creates_batch_and_raw_rows(db_session: Session) -> None:
    service = _make_service(db_session)
    content = (
        "date,amount,type,account,category,comment\n"
        "2026-12-01,150.50,expense,Карта,Продукты,Кофе и круассан\n"
        "2026-12-02,60000.00,income,Карта,Зарплата, Аванс \n"
    ).encode()

    result = service.upload_csv(
        filename="operations.csv",
        content_type="text/csv",
        content=content,
    )

    assert result.id > 0
    assert result.file_name == "operations.csv"
    assert result.import_status == ImportBatchStatus.UPLOADED
    assert result.encoding == "utf-8"
    assert result.delimiter == ","
    assert result.columns == ["date", "amount", "type", "account", "category", "comment"]
    assert result.total_rows == 2
    assert result.created_at is not None

    batch = db_session.get(ImportBatch, result.id)
    assert batch is not None
    assert batch.column_mapping is None
    assert batch.import_status == ImportBatchStatus.UPLOADED.value

    rows = list(
        db_session.scalars(
            select(ImportRow)
            .where(ImportRow.import_batch_id == result.id)
            .order_by(ImportRow.row_number.asc())
        ).all()
    )
    assert len(rows) == 2
    assert rows[0].row_number == 1
    assert rows[0].row_status == ImportRowStatus.PENDING.value
    assert rows[0].raw_data == {
        "date": "2026-12-01",
        "amount": "150.50",
        "type": "expense",
        "account": "Карта",
        "category": "Продукты",
        "comment": "Кофе и круассан",
    }
    assert rows[1].row_number == 2
    assert rows[1].row_status == ImportRowStatus.PENDING.value
    assert rows[1].raw_data["comment"] == " Аванс "


def test_upload_csv_utf8_sig_semicolon_strips_bom(db_session: Session) -> None:
    service = _make_service(db_session)
    content = (
        "Дата;Сумма;Категория\r\n"
        '01.12.2026;"123,45";Продукты\r\n'
    ).encode("utf-8-sig")

    result = service.upload_csv(
        filename="bank.csv",
        content_type="application/vnd.ms-excel",
        content=content,
    )

    assert result.encoding == "utf-8-sig"
    assert result.delimiter == ";"
    assert result.columns == ["Дата", "Сумма", "Категория"]
    assert result.total_rows == 1

    row = db_session.scalar(
        select(ImportRow).where(ImportRow.import_batch_id == result.id)
    )
    assert row is not None
    assert row.raw_data == {
        "Дата": "01.12.2026",
        "Сумма": "123,45",
        "Категория": "Продукты",
    }


def test_upload_csv_semicolon_preferred_when_values_contain_commas(
    db_session: Session,
) -> None:
    service = _make_service(db_session)
    content = (
        "Дата;Сумма;Комментарий\n"
        '2026-12-01;100,50;"Кофе, чай, печенье"\n'
    ).encode()

    result = service.upload_csv(
        filename="commas.csv",
        content_type="text/csv",
        content=content,
    )

    assert result.delimiter == ";"
    assert result.columns == ["Дата", "Сумма", "Комментарий"]
    assert result.total_rows == 1


def test_upload_csv_comma_preferred_when_values_contain_semicolons(
    db_session: Session,
) -> None:
    service = _make_service(db_session)
    content = (
        b"date,amount,comment\n"
        b'2026-12-01,100.50,"a; b; c; d"\n'
    )

    result = service.upload_csv(
        filename="semicolons.csv",
        content_type="text/csv",
        content=content,
    )

    assert result.delimiter == ","
    assert result.columns == ["date", "amount", "comment"]
    assert result.total_rows == 1


def test_upload_csv_skips_blank_lines_and_preserves_sequential_row_numbers(
    db_session: Session,
) -> None:
    service = _make_service(db_session)
    content = (
        b"\n"
        b"date,amount\n"
        b"\n"
        b"2026-12-01,100\n"
        b"   ,   \n"
        b"2026-12-02,200\n"
        b"\n"
    )

    result = service.upload_csv(
        filename="blanks.csv",
        content_type="text/csv",
        content=content,
    )

    assert result.total_rows == 2
    rows = list(
        db_session.scalars(
            select(ImportRow)
            .where(ImportRow.import_batch_id == result.id)
            .order_by(ImportRow.row_number.asc())
        ).all()
    )
    assert [r.row_number for r in rows] == [1, 2]
    assert [r.raw_data["amount"] for r in rows] == ["100", "200"]


def test_upload_csv_pads_short_row_and_keeps_extra_columns(db_session: Session) -> None:
    service = _make_service(db_session)
    content = (
        b"date,amount,comment\n"
        b"2026-12-01,100\n"
        b"2026-12-02,200,ok,extra1,extra2\n"
    )

    result = service.upload_csv(
        filename="ragged.csv",
        content_type="text/csv",
        content=content,
    )

    rows = list(
        db_session.scalars(
            select(ImportRow)
            .where(ImportRow.import_batch_id == result.id)
            .order_by(ImportRow.row_number.asc())
        ).all()
    )
    assert rows[0].raw_data == {"date": "2026-12-01", "amount": "100", "comment": ""}
    assert rows[1].raw_data == {
        "date": "2026-12-02",
        "amount": "200",
        "comment": "ok",
        "_extra": ["extra1", "extra2"],
    }


def test_upload_csv_sanitizes_path_in_filename(db_session: Session) -> None:
    service = _make_service(db_session)
    content = b"date,amount\n2026-12-01,100\n"

    result = service.upload_csv(
        filename="../../exports/statement.CSV",
        content_type="text/csv",
        content=content,
    )

    assert result.file_name == "statement.CSV"


@pytest.mark.parametrize(
    "filename",
    [None, "", "   ", "data.xlsx", "notes.txt", "data.json", "report.pdf", "noext", ".csv"],
)
def test_upload_csv_rejects_non_csv_filenames(
    db_session: Session,
    filename: str | None,
) -> None:
    service = _make_service(db_session)
    content = b"date,amount\n2026-12-01,100\n"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename=filename, content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_FILE_FORMAT"


@pytest.mark.parametrize(
    "content_type",
    [
        "application/pdf",
        "image/png",
        "application/json",
        "text/html",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ],
)
def test_upload_csv_rejects_disallowed_mime_types(
    db_session: Session,
    content_type: str,
) -> None:
    service = _make_service(db_session)
    content = b"date,amount\n2026-12-01,100\n"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="data.csv", content_type=content_type, content=content)

    assert exc_info.value.code == "INVALID_FILE_FORMAT"


@pytest.mark.parametrize(
    "content_type",
    [
        None,
        "text/csv",
        "text/csv; charset=utf-8",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    ],
)
def test_upload_csv_allows_common_csv_mime_types(
    db_session: Session,
    content_type: str | None,
) -> None:
    service = _make_service(db_session)
    content = b"date,amount\n2026-12-01,100\n"

    result = service.upload_csv(filename="data.csv", content_type=content_type, content=content)

    assert result.total_rows == 1


def test_upload_csv_rejects_binary_content_with_null_bytes(db_session: Session) -> None:
    service = _make_service(db_session)
    content = b"PK\x03\x04\x00\x00date,amount\n2026-12-01,100\n"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="fake.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_FILE_FORMAT"


def test_upload_csv_rejects_oversized_file(db_session: Session) -> None:
    service = _make_service(db_session)
    content = b"a" * (MAX_CSV_FILE_SIZE_BYTES + 1)

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="huge.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "FILE_TOO_LARGE"


def test_upload_csv_rejects_filename_too_long(db_session: Session) -> None:
    service = _make_service(db_session)
    filename = "a" * 252 + ".csv"
    content = b"date,amount\n2026-12-01,100\n"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename=filename, content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_FILE_NAME"


@pytest.mark.parametrize(
    "content",
    [b"", b"   \r\n  ", b"\xef\xbb\xbf\r\n", b"date,amount\n", b"date,amount\r\n   \r\n"],
)
def test_upload_csv_rejects_empty_or_header_only_file(
    db_session: Session,
    content: bytes,
) -> None:
    service = _make_service(db_session)

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="empty.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "EMPTY_CSV_FILE"


def test_upload_csv_rejects_invalid_utf8_encoding(db_session: Session) -> None:
    service = _make_service(db_session)
    content = "Дата;Сумма\n2026-12-01;100\n".encode("windows-1251")

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="cp1251.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_CSV_ENCODING"


@pytest.mark.parametrize(
    "content",
    [
        b"date\tamount\tcategory\n2026-12-01\t100\tFood\n",
        b"date|amount|category\n2026-12-01|100|Food\n",
        b"just plain text\nanother line\n",
    ],
)
def test_upload_csv_rejects_unsupported_delimiter(
    db_session: Session,
    content: bytes,
) -> None:
    service = _make_service(db_session)

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="bad_delim.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_CSV_DELIMITER"


@pytest.mark.parametrize(
    "content",
    [
        "Дата;;Сумма\n2026-12-01;foo;100\n".encode(),
        "Дата,Дата,Сумма\n2026-12-01,2026-12-02,100\n".encode(),
    ],
)
def test_upload_csv_rejects_empty_or_duplicate_headers(
    db_session: Session,
    content: bytes,
) -> None:
    service = _make_service(db_session)

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="bad_header.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_CSV_HEADER"


def test_upload_csv_rejects_malformed_quotes(db_session: Session) -> None:
    service = _make_service(db_session)
    content = b'date,amount,comment\n2026-12-01,100,"unclosed quote\n'

    with pytest.raises(BusinessRuleError) as exc_info:
        service.upload_csv(filename="bad_quotes.csv", content_type="text/csv", content=content)

    assert exc_info.value.code == "INVALID_CSV_FORMAT"


def test_map_csv_saves_mapping_and_detects_unmatched_references(db_session: Session) -> None:
    card, _archived, expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="ops.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория;Комментарий\n"
            "2026-12-01;100;expense;карта;продукты;Обед\n"
            "2026-12-02;200;expense;Сбер;Кафе;Кофе\n"
            "2026-12-03;300;expense;Тинькофф;Неизвестная;\n"
            "2026-12-04;400;expense;;;\n"
        ).encode(),
    )

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
                comment="Комментарий",
            ),
            account_mapping={"Сбер": card.id},
            category_mapping={"Кафе": expense.id},
        ),
    )

    assert result.id == uploaded.id
    assert result.file_name == "ops.csv"
    assert result.import_status == ImportBatchStatus.PREVIEWED
    assert result.total_rows == 4
    assert result.account_mapping == {"Сбер": card.id}
    assert result.category_mapping == {"Кафе": expense.id}
    assert result.unmatched_accounts == ["Тинькофф"]
    assert result.unmatched_categories == ["Неизвестная"]

    batch = db_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    assert batch.import_status == ImportBatchStatus.PREVIEWED.value
    assert batch.column_mapping == {
        "columns": {
            "date": "Дата",
            "amount": "Сумма",
            "operation_type": "Тип",
            "account": "Счёт",
            "category": "Категория",
            "comment": "Комментарий",
        },
        "accounts": {"Сбер": card.id},
        "categories": {"Кафе": expense.id},
    }


def test_map_csv_leaves_ambiguous_category_name_unmatched(db_session: Session) -> None:
    _card, _archived, expense, income, _inactive = _seed_references(db_session)
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    category_service.create_category(
        CategoryCreate(
            name="Прочее",
            category_type=CategoryType.EXPENSE,
            parent_id=expense.id,
        )
    )
    category_service.create_category(
        CategoryCreate(
            name="Прочее",
            category_type=CategoryType.INCOME,
            parent_id=income.id,
        )
    )

    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="ambig.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Карта,Прочее\n"
        ).encode(),
    )

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    assert result.unmatched_accounts == []
    assert result.unmatched_categories == ["Прочее"]


def test_map_csv_remapping_resets_previous_row_validation_state(db_session: Session) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="remap.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Карта,Продукты\n"
        ).encode(),
    )
    batch = db_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    batch.import_status = ImportBatchStatus.PREVIEWED.value
    row = db_session.scalar(select(ImportRow).where(ImportRow.import_batch_id == uploaded.id))
    assert row is not None
    row.row_status = ImportRowStatus.ERROR.value
    row.error_message = "Старая ошибка"
    row.parsed_amount = Decimal("100.00")
    row.parsed_date = date(2026, 12, 1)
    row.parsed_type = "expense"
    row.parsed_account_name = "Карта"
    row.parsed_category_name = "Продукты"
    row.duplicate_hash = "abc"
    db_session.commit()

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    assert result.import_status == ImportBatchStatus.PREVIEWED
    db_session.refresh(row)
    assert row.row_status == ImportRowStatus.VALID.value
    assert row.error_message is None
    assert row.parsed_amount == Decimal("100.00")
    assert row.parsed_date == date(2026, 12, 1)
    assert row.parsed_type == "expense"
    assert row.parsed_account_name == "Карта"
    assert row.parsed_category_name == "Продукты"
    assert row.duplicate_hash is not None


def test_map_csv_raises_not_found_for_missing_batch(db_session: Session) -> None:
    service = _make_service(db_session)

    with pytest.raises(NotFoundError) as exc_info:
        service.map_csv(
            999999,
            ImportMappingRequest(
                column_mapping=ImportColumnMapping(
                    date="Дата",
                    amount="Сумма",
                    operation_type="Тип",
                    account="Счёт",
                    category="Категория",
                )
            ),
        )

    assert exc_info.value.code == "IMPORT_BATCH_NOT_FOUND"


@pytest.mark.parametrize(
    "status",
    [
        ImportBatchStatus.COMPLETED,
        ImportBatchStatus.PARTIAL,
        ImportBatchStatus.FAILED,
    ],
)
def test_map_csv_rejects_already_processed_batch(
    db_session: Session,
    status: ImportBatchStatus,
) -> None:
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="done.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Карта,Продукты\n"
        ).encode(),
    )
    batch = db_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    batch.import_status = status.value
    db_session.commit()

    with pytest.raises(BusinessRuleError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(
                column_mapping=ImportColumnMapping(
                    date="Дата",
                    amount="Сумма",
                    operation_type="Тип",
                    account="Счёт",
                    category="Категория",
                )
            ),
        )

    assert exc_info.value.code == "IMPORT_BATCH_ALREADY_PROCESSED"


def test_map_csv_rejects_missing_csv_column(db_session: Session) -> None:
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="cols.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Карта,Продукты\n"
        ).encode(),
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(
                column_mapping=ImportColumnMapping(
                    date="НетТакойКолонки",
                    amount="Сумма",
                    operation_type="Тип",
                    account="Счёт",
                    category="Категория",
                )
            ),
        )

    assert exc_info.value.code == "INVALID_COLUMN_MAPPING"


def test_map_csv_validates_manual_account_and_category_mappings(db_session: Session) -> None:
    _card, archived, _expense, _income, inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="refs.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Сбер,Кафе\n"
        ).encode(),
    )
    cols = ImportColumnMapping(
        date="Дата",
        amount="Сумма",
        operation_type="Тип",
        account="Счёт",
        category="Категория",
    )

    with pytest.raises(NotFoundError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(column_mapping=cols, account_mapping={"Сбер": 99999}),
        )
    assert exc_info.value.code == "ACCOUNT_NOT_FOUND"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(column_mapping=cols, account_mapping={"Сбер": archived.id}),
        )
    assert exc_info.value.code == "ACCOUNT_ARCHIVED"

    with pytest.raises(NotFoundError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(column_mapping=cols, category_mapping={"Кафе": 99999}),
        )
    assert exc_info.value.code == "CATEGORY_NOT_FOUND"

    with pytest.raises(BusinessRuleError) as exc_info:
        service.map_csv(
            uploaded.id,
            ImportMappingRequest(column_mapping=cols, category_mapping={"Кафе": inactive.id}),
        )
    assert exc_info.value.code == "CATEGORY_INACTIVE"


def test_map_csv_validates_rows_and_collects_field_errors(db_session: Session) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="validation.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория\n"
            "01.12.2026;\"1\xa0250,50\";EXPENSE;карта;продукты\n"
            "2026/12/02;100;expense;Карта;Продукты\n"
            "32.01.2026;-50;transfer_in;Неизвестный;Зарплата\n"
            "02/12/2026;0;expense;Карта;Зарплата\n"
            "2026-12-03;abc;expense;Карта;Продукты;лишнее\n"
            "2026-12-04;;bad;;\n"
        ).encode(),
    )

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    assert result.import_status == ImportBatchStatus.PREVIEWED
    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert len(rows) == 6

    # Row 1: valid with Russian date, NBSP thousands separator and decimal comma
    assert rows[0].row_status == ImportRowStatus.VALID.value
    assert rows[0].parsed_date == date(2026, 12, 1)
    assert rows[0].parsed_amount == Decimal("1250.50")
    assert rows[0].parsed_type == "expense"
    assert rows[0].parsed_account_name == "Карта"
    assert rows[0].parsed_category_name == "Продукты"
    assert rows[0].duplicate_hash is not None
    assert rows[0].error_message is None

    # Row 2: invalid date format YYYY/MM/DD
    assert rows[1].row_status == ImportRowStatus.ERROR.value
    assert rows[1].parsed_date is None
    assert rows[1].duplicate_hash is None
    assert rows[1].error_message is not None
    assert "Некорректная дата" in rows[1].error_message

    # Row 3: invalid calendar date, negative amount, disallowed type, unknown account
    assert rows[2].row_status == ImportRowStatus.ERROR.value
    assert rows[2].error_message is not None
    assert "Некорректная дата" in rows[2].error_message
    assert "Некорректный тип операции" in rows[2].error_message
    assert "больше нуля" in rows[2].error_message
    assert "Неизвестный" in rows[2].error_message

    # Row 4: valid DD/MM/YYYY, zero amount, category type mismatch
    assert rows[3].row_status == ImportRowStatus.ERROR.value
    assert rows[3].parsed_date == date(2026, 12, 2)
    assert rows[3].error_message is not None
    assert "больше нуля" in rows[3].error_message
    assert "не совпадает с типом операции" in rows[3].error_message

    # Row 5: non-numeric amount and extra column
    assert rows[4].row_status == ImportRowStatus.ERROR.value
    assert rows[4].error_message is not None
    assert "Некорректная сумма" in rows[4].error_message
    assert "лишних колонок" in rows[4].error_message

    # Row 6: empty amount, invalid type, missing account and category
    assert rows[5].row_status == ImportRowStatus.ERROR.value
    assert rows[5].error_message is not None
    assert "Сумма не указана" in rows[5].error_message
    assert "Некорректный тип операции" in rows[5].error_message
    assert "Счет не указан" in rows[5].error_message
    assert "Категория не указана" in rows[5].error_message


def test_map_csv_all_error_rows_still_persists_mapping_and_returns_response(
    db_session: Session,
) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="all_errors.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "bad-date,-10,expense,Карта,Продукты\n"
        ).encode(),
    )

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    assert result.id == uploaded.id
    assert result.import_status == ImportBatchStatus.PREVIEWED
    assert result.total_rows == 1
    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert rows[0].row_status == ImportRowStatus.ERROR.value


def test_map_csv_detects_duplicates_against_db_and_within_file(db_session: Session) -> None:
    card, _archived, expense, _income, _inactive = _seed_references(db_session)
    db_session.add(
        FinancialOperation(
            account_id=card.id,
            category_id=expense.id,
            operation_type=OperationType.EXPENSE.value,
            amount=Decimal("1500.00"),
            operation_date=date(2026, 12, 5),
            comment="Существующая операция",
        )
    )
    db_session.commit()

    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="dups.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория;Комментарий\n"
            '05.12.2026;"1 500,00";expense;Сбер;Продукты;Другой коммент\n'
            "2026-12-06;300;expense;Карта;Продукты;Кофе 1\n"
            '06.12.2026;"300,00";expense;Сбер;Продукты;Кофе 2\n'
            "2026-12-07;450.50;expense;Карта;Продукты;Уникальная\n"
        ).encode(),
    )

    service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
                comment="Комментарий",
            ),
            account_mapping={"Сбер": card.id},
        ),
    )

    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert [r.row_status for r in rows] == [
        ImportRowStatus.DUPLICATE.value,
        ImportRowStatus.VALID.value,
        ImportRowStatus.DUPLICATE.value,
        ImportRowStatus.VALID.value,
    ]
    assert rows[0].error_message == "Похожая операция уже существует в журнале."
    assert rows[0].duplicate_hash == compute_duplicate_hash(
        card.id, OperationType.EXPENSE, Decimal("1500.00"), date(2026, 12, 5)
    )
    assert rows[1].duplicate_hash == rows[2].duplicate_hash
    assert rows[2].error_message == "Дубликат строки внутри CSV-файла."
    assert rows[3].error_message is None


def test_map_csv_prefers_active_category_over_inactive_with_same_name(
    db_session: Session,
) -> None:
    _card, _archived, expense, _income, _inactive = _seed_references(db_session)
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    old_cat = category_service.create_category(
        CategoryCreate(name="Такси", category_type=CategoryType.EXPENSE)
    )
    category_service.deactivate_category(old_cat.id)
    category_service.create_category(
        CategoryCreate(
            name="Такси",
            category_type=CategoryType.EXPENSE,
            parent_id=expense.id,
        )
    )

    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="inactive_same_name.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,250,expense,Карта,Такси\n"
        ).encode(),
    )

    result = service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    assert result.unmatched_categories == []
    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert rows[0].row_status == ImportRowStatus.VALID.value
    assert rows[0].parsed_category_name == "Такси"


def test_get_operation_duplicate_keys_filters_correctly(db_session: Session) -> None:
    card, _archived, expense, income, _inactive = _seed_references(db_session)
    repo = ImportRepository(db_session)

    assert repo.get_operation_duplicate_keys([], date(2026, 12, 1), date(2026, 12, 31)) == []

    db_session.add_all(
        [
            FinancialOperation(
                account_id=card.id,
                category_id=expense.id,
                operation_type=OperationType.EXPENSE.value,
                amount=Decimal("100.00"),
                operation_date=date(2026, 12, 10),
            ),
            FinancialOperation(
                account_id=card.id,
                category_id=income.id,
                operation_type=OperationType.INCOME.value,
                amount=Decimal("500.00"),
                operation_date=date(2026, 12, 15),
            ),
            FinancialOperation(
                account_id=card.id,
                category_id=None,
                operation_type=OperationType.OPENING_BALANCE.value,
                amount=Decimal("1000.00"),
                operation_date=date(2026, 12, 10),
            ),
            FinancialOperation(
                account_id=card.id,
                category_id=expense.id,
                operation_type=OperationType.EXPENSE.value,
                amount=Decimal("999.00"),
                operation_date=date(2026, 11, 1),
            ),
        ]
    )
    db_session.commit()

    keys = repo.get_operation_duplicate_keys(
        {card.id}, date(2026, 12, 1), date(2026, 12, 31)
    )
    assert set(keys) == {
        (card.id, OperationType.EXPENSE.value, Decimal("100.00"), date(2026, 12, 10)),
        (card.id, OperationType.INCOME.value, Decimal("500.00"), date(2026, 12, 15)),
    }


def test_preview_batch_filters_paginates_and_returns_summary(db_session: Session) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="preview.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-01,100,expense,Карта,Продукты\n"
            "2026-12-01,100,expense,Карта,Продукты\n"
            "2026-12-02,200,expense,Карта,Продукты\n"
            "bad-date,300,expense,Карта,Продукты\n"
        ).encode(),
    )
    service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    all_preview = service.preview_batch(uploaded.id, ImportPreviewFilter(limit=2, offset=0))
    assert all_preview.id == uploaded.id
    assert all_preview.import_status == ImportBatchStatus.PREVIEWED
    assert all_preview.summary.total_rows == 4
    assert all_preview.summary.valid == 2
    assert all_preview.summary.duplicate == 1
    assert all_preview.summary.error == 1
    assert all_preview.total == 4
    assert len(all_preview.rows) == 2
    assert [r.row_number for r in all_preview.rows] == [1, 2]

    valid_only = service.preview_batch(
        uploaded.id, ImportPreviewFilter(row_status=ImportRowStatus.VALID, limit=1, offset=1)
    )
    assert valid_only.summary.total_rows == 4
    assert valid_only.total == 2
    assert len(valid_only.rows) == 1
    assert valid_only.rows[0].row_number == 3
    assert valid_only.rows[0].row_status == ImportRowStatus.VALID


def test_commit_batch_partial_import_recalculates_budget_and_allows_get_and_preview(
    db_session: Session,
) -> None:
    card, _archived, expense, income, _inactive = _seed_references(db_session)
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    budget_service = BudgetService(
        db=db_session,
        repo=BudgetRepository(db_session),
        category_service=category_service,
    )
    period = budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=expense.id, planned_amount=Decimal("1000.00")),
    )

    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="partial.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория;Комментарий\n"
            "2026-12-01;400;expense;Карта;Продукты;Обед\n"
            "2026-12-01;400;expense;Карта;Продукты;Дубль\n"
            "2026-12-02;700;expense;Карта;Продукты;Ужин\n"
            "2026-12-03;5000;income;Карта;Зарплата;Премия\n"
            "bad-date;100;expense;Карта;Продукты;Ошибка\n"
        ).encode(),
    )
    service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
                comment="Комментарий",
            )
        ),
    )

    committed = service.commit_batch(uploaded.id)
    assert committed.id == uploaded.id
    assert committed.import_status == ImportBatchStatus.PARTIAL
    assert committed.summary.total_rows == 5
    assert committed.summary.imported == 3
    assert committed.summary.duplicate == 1
    assert committed.summary.error == 1

    # Financial operations created and linked to import rows
    ops = list(db_session.scalars(select(FinancialOperation)).all())
    assert len(ops) == 3
    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert rows[0].financial_operation_id is not None
    assert rows[1].financial_operation_id is None
    assert rows[2].financial_operation_id is not None
    assert rows[3].financial_operation_id is not None
    assert rows[4].financial_operation_id is None

    # BudgetFact recalculated for expense operations (400 + 700 = 1100, exceeded by 100)
    plan_fact = budget_service.get_plan_fact(period.id)
    expense_item = next(item for item in plan_fact.items if item.category_id == expense.id)
    assert expense_item.actual_amount == Decimal("1100.00")
    assert expense_item.exceeded_amount == Decimal("100.00")

    # GET batch and GET preview still work after commit
    batch_read = service.get_batch(uploaded.id)
    assert batch_read.import_status == ImportBatchStatus.PARTIAL
    assert batch_read.summary.imported == 3
    preview_after = service.preview_batch(uploaded.id, ImportPreviewFilter())
    assert preview_after.import_status == ImportBatchStatus.PARTIAL


def test_commit_batch_completed_and_recheck_duplicates_and_failed(db_session: Session) -> None:
    card, _archived, expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)

    # Completed batch (100% valid)
    uploaded_ok = service.upload_csv(
        filename="ok.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-10,250,expense,Карта,Продукты\n"
        ).encode(),
    )
    service.map_csv(
        uploaded_ok.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )
    committed_ok = service.commit_batch(uploaded_ok.id)
    assert committed_ok.import_status == ImportBatchStatus.COMPLETED
    assert committed_ok.summary.imported == 1

    # Duplicate inserted AFTER mapping -> caught during commit -> FAILED (0 imported)
    uploaded_dup = service.upload_csv(
        filename="late_dup.csv",
        content_type="text/csv",
        content=(
            "Дата,Сумма,Тип,Счёт,Категория\n"
            "2026-12-11,333,expense,Карта,Продукты\n"
        ).encode(),
    )
    service.map_csv(
        uploaded_dup.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )
    db_session.add(
        FinancialOperation(
            account_id=card.id,
            category_id=expense.id,
            operation_type=OperationType.EXPENSE.value,
            amount=Decimal("333.00"),
            operation_date=date(2026, 12, 11),
        )
    )
    db_session.commit()

    committed_dup = service.commit_batch(uploaded_dup.id)
    assert committed_dup.import_status == ImportBatchStatus.FAILED
    assert committed_dup.summary.imported == 0
    assert committed_dup.summary.duplicate == 1


def test_commit_batch_rejects_unpreviewed_and_already_processed(db_session: Session) -> None:
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="raw.csv",
        content_type="text/csv",
        content="Дата,Сумма,Тип,Счёт,Категория\n2026-12-01,100,expense,Карта,Продукты\n".encode(),
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        service.commit_batch(uploaded.id)
    assert exc_info.value.code == "IMPORT_BATCH_NOT_PREVIEWED"

    batch = db_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    batch.import_status = ImportBatchStatus.COMPLETED.value
    db_session.commit()

    with pytest.raises(BusinessRuleError) as exc_info:
        service.commit_batch(uploaded.id)
    assert exc_info.value.code == "IMPORT_BATCH_ALREADY_PROCESSED"


def test_get_batch_and_preview_raise_not_found_for_missing_batch(db_session: Session) -> None:
    service = _make_service(db_session)

    with pytest.raises(NotFoundError) as exc_info:
        service.get_batch(999999)
    assert exc_info.value.code == "IMPORT_BATCH_NOT_FOUND"

    with pytest.raises(NotFoundError) as exc_info:
        service.preview_batch(999999, ImportPreviewFilter())
    assert exc_info.value.code == "IMPORT_BATCH_NOT_FOUND"


def test_upload_csv_persists_file_format_encoding_and_delimiter(db_session: Session) -> None:
    service = _make_service(db_session)
    content = (
        "Дата;Сумма;Тип;Счёт;Категория\r\n"
        '2026-12-01;"450,00";расход;Карта;Продукты\r\n'
    ).encode("utf-8-sig")

    uploaded = service.upload_csv(
        filename="bank.csv",
        content_type="text/csv",
        content=content,
    )

    assert uploaded.file_format == "csv"
    assert uploaded.encoding == "utf-8-sig"
    assert uploaded.delimiter == ";"

    batch = db_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    assert batch.file_format == "csv"
    assert batch.encoding == "utf-8-sig"
    assert batch.delimiter == ";"

    loaded = service.get_batch(uploaded.id)
    assert loaded.file_format == "csv"
    assert loaded.encoding == "utf-8-sig"
    assert loaded.delimiter == ";"


def test_map_csv_accepts_russian_operation_types(db_session: Session) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="ru_types.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория\n"
            "2026-12-01;500,00;Расход;Карта;Продукты\n"
            "2026-12-02;60000,00; доход ;Карта;Зарплата\n"
            "2026-12-03;100,00;ДОХОД;Карта;Продукты\n"
        ).encode(),
    )

    service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert rows[0].row_status == ImportRowStatus.VALID.value
    assert rows[0].parsed_type == OperationType.EXPENSE.value
    assert rows[1].row_status == ImportRowStatus.VALID.value
    assert rows[1].parsed_type == OperationType.INCOME.value
    assert rows[2].row_status == ImportRowStatus.ERROR.value
    assert rows[2].parsed_type == OperationType.INCOME.value
    assert rows[2].error_message is not None
    assert "не совпадает с типом операции" in rows[2].error_message


def test_map_csv_parses_russian_and_english_amount_formats(db_session: Session) -> None:
    _card, _archived, _expense, _income, _inactive = _seed_references(db_session)
    service = _make_service(db_session)
    uploaded = service.upload_csv(
        filename="amounts.csv",
        content_type="text/csv",
        content=(
            "Дата;Сумма;Тип;Счёт;Категория\n"
            '2026-12-01;"1,000.50";expense;Карта;Продукты\n'
            '2026-12-02;"1,234,567.89";expense;Карта;Продукты\n'
            '2026-12-03;"1 250,50";expense;Карта;Продукты\n'
            '2026-12-04;"1.250,50";expense;Карта;Продукты\n'
            '2026-12-05;"1,234,567";expense;Карта;Продукты\n'
            '2026-12-06;"1,23.45";expense;Карта;Продукты\n'
            '2026-12-07;"1.000.50";expense;Карта;Продукты\n'
        ).encode(),
    )

    service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
            )
        ),
    )

    rows = ImportRepository(db_session).get_rows_by_batch(uploaded.id)
    assert rows[0].row_status == ImportRowStatus.VALID.value
    assert rows[0].parsed_amount == Decimal("1000.50")
    assert rows[1].row_status == ImportRowStatus.VALID.value
    assert rows[1].parsed_amount == Decimal("1234567.89")
    assert rows[2].row_status == ImportRowStatus.VALID.value
    assert rows[2].parsed_amount == Decimal("1250.50")
    assert rows[3].row_status == ImportRowStatus.VALID.value
    assert rows[3].parsed_amount == Decimal("1250.50")
    assert rows[4].row_status == ImportRowStatus.VALID.value
    assert rows[4].parsed_amount == Decimal("1234567.00")
    assert rows[5].row_status == ImportRowStatus.ERROR.value
    assert rows[5].error_message is not None
    assert "Некорректная сумма" in rows[5].error_message
    assert rows[6].row_status == ImportRowStatus.ERROR.value
    assert rows[6].error_message is not None
    assert "Некорректная сумма" in rows[6].error_message


def test_compute_duplicate_hash_is_deterministic_and_normalizes_amount() -> None:
    import hashlib

    base = compute_duplicate_hash(
        account_id=1,
        operation_type=OperationType.EXPENSE,
        amount=Decimal("100.00"),
        operation_date=date(2026, 12, 1),
    )
    expected = hashlib.sha256(b"1|expense|100.00|2026-12-01").hexdigest()
    assert base == expected

    # Quantizes amount to 2 decimals (ROUND_HALF_UP)
    assert (
        compute_duplicate_hash(
            account_id=1,
            operation_type=OperationType.EXPENSE,
            amount=Decimal("100.004"),
            operation_date=date(2026, 12, 1),
        )
        == base
    )
    assert (
        compute_duplicate_hash(
            account_id=1,
            operation_type=OperationType.EXPENSE,
            amount=Decimal("100"),
            operation_date=date(2026, 12, 1),
        )
        == base
    )

    # Sensitive to every key component
    assert (
        compute_duplicate_hash(2, OperationType.EXPENSE, Decimal("100.00"), date(2026, 12, 1))
        != base
    )
    assert (
        compute_duplicate_hash(1, OperationType.INCOME, Decimal("100.00"), date(2026, 12, 1))
        != base
    )
    assert (
        compute_duplicate_hash(1, OperationType.EXPENSE, Decimal("100.01"), date(2026, 12, 1))
        != base
    )
    assert (
        compute_duplicate_hash(1, OperationType.EXPENSE, Decimal("100.00"), date(2026, 12, 2))
        != base
    )
