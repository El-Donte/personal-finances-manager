import pytest
from pydantic import ValidationError

from app.core.enums import ImportBatchStatus
from app.schemas.dto.import_data import (
    ImportColumnMapping,
    ImportMappingRequest,
    ImportMappingResponse,
)


def test_import_column_mapping_strips_fields_and_normalizes_empty_comment() -> None:
    mapping = ImportColumnMapping(
        date=" Дата ",
        amount=" Сумма ",
        operation_type=" Тип ",
        account=" Счёт ",
        category=" Категория ",
        comment="   ",
    )

    assert mapping.date == "Дата"
    assert mapping.amount == "Сумма"
    assert mapping.operation_type == "Тип"
    assert mapping.account == "Счёт"
    assert mapping.category == "Категория"
    assert mapping.comment is None


@pytest.mark.parametrize(
    "field",
    ["date", "amount", "operation_type", "account", "category"],
)
def test_import_column_mapping_rejects_blank_required_fields(field: str) -> None:
    payload = {
        "date": "Дата",
        "amount": "Сумма",
        "operation_type": "Тип",
        "account": "Счёт",
        "category": "Категория",
    }
    payload[field] = "   "

    with pytest.raises(ValidationError):
        ImportColumnMapping(**payload)


def test_import_column_mapping_rejects_duplicate_columns() -> None:
    with pytest.raises(ValidationError, match="повторя"):
        ImportColumnMapping(
            date="Дата",
            amount="Дата",
            operation_type="Тип",
            account="Счёт",
            category="Категория",
        )


def test_import_column_mapping_rejects_comment_duplicating_required_column() -> None:
    with pytest.raises(ValidationError, match="повторя"):
        ImportColumnMapping(
            date="Дата",
            amount="Сумма",
            operation_type="Тип",
            account="Счёт",
            category="Категория",
            comment="Сумма",
        )


def test_import_mapping_request_defaults_and_strips_reference_keys() -> None:
    request = ImportMappingRequest(
        column_mapping=ImportColumnMapping(
            date="Дата",
            amount="Сумма",
            operation_type="Тип",
            account="Счёт",
            category="Категория",
        ),
        account_mapping={" Сбер ": 1},
        category_mapping={" Кафе ": 5},
    )

    assert request.account_mapping == {"Сбер": 1}
    assert request.category_mapping == {"Кафе": 5}


def test_import_mapping_request_rejects_empty_key_non_positive_id_and_duplicate_key() -> None:
    base_mapping = ImportColumnMapping(
        date="Дата",
        amount="Сумма",
        operation_type="Тип",
        account="Счёт",
        category="Категория",
    )

    with pytest.raises(ValidationError):
        ImportMappingRequest(column_mapping=base_mapping, account_mapping={"  ": 1})

    with pytest.raises(ValidationError):
        ImportMappingRequest(column_mapping=base_mapping, account_mapping={"Сбер": 0})

    with pytest.raises(ValidationError):
        ImportMappingRequest(column_mapping=base_mapping, category_mapping={"Еда": -3})

    with pytest.raises(ValidationError):
        ImportMappingRequest(
            column_mapping=base_mapping,
            account_mapping={"Сбер": 1, " Сбер ": 2},
        )


def test_import_mapping_request_rejects_case_insensitive_duplicate_keys() -> None:
    base_mapping = ImportColumnMapping(
        date="Дата",
        amount="Сумма",
        operation_type="Тип",
        account="Счёт",
        category="Категория",
    )

    with pytest.raises(ValidationError, match="Повторяющееся название"):
        ImportMappingRequest(
            column_mapping=base_mapping,
            account_mapping={"Карта": 1, "карта": 2},
        )

    with pytest.raises(ValidationError, match="Повторяющееся название"):
        ImportMappingRequest(
            column_mapping=base_mapping,
            category_mapping={"Продукты": 1, "продукты": 2},
        )


def test_import_mapping_response_serialization() -> None:
    response = ImportMappingResponse(
        id=1,
        file_name="statement.csv",
        import_status=ImportBatchStatus.MAPPED,
        column_mapping=ImportColumnMapping(
            date="Дата",
            amount="Сумма",
            operation_type="Тип",
            account="Счёт",
            category="Категория",
            comment="Комментарий",
        ),
        account_mapping={"Сбер": 1},
        category_mapping={},
        total_rows=10,
        unmatched_accounts=[],
        unmatched_categories=["Кафе"],
    )

    assert response.import_status == ImportBatchStatus.MAPPED
    assert response.unmatched_categories == ["Кафе"]
    assert response.total_rows == 10
