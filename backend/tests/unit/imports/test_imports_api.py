import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType
from app.db.session import get_db
from app.main import app
from app.models.import_data import ImportBatch, ImportRow
from app.repositories.account_repo import AccountRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.category import CategoryCreate
from app.services.account_service import AccountService
from app.services.category_service import CategoryService


@pytest.fixture()
def client(db_session: Session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_upload_csv_endpoint_returns_201_and_persists_rows(
    client: TestClient,
    db_session: Session,
) -> None:
    csv_bytes = (
        "Дата;Сумма;Тип;Счёт;Категория;Комментарий\r\n"
        '2026-12-01;"450,00";expense;Карта;Еда;Обед\r\n'
        '2026-12-02;"50000,00";income;Карта;Зарплата;\r\n'
    ).encode("utf-8-sig")

    response = client.post(
        "/api/v1/imports/upload",
        files={"file": ("statement.csv", csv_bytes, "text/csv")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["file_name"] == "statement.csv"
    assert body["import_status"] == "uploaded"
    assert body["file_format"] == "csv"
    assert body["encoding"] == "utf-8-sig"
    assert body["delimiter"] == ";"
    assert body["columns"] == ["Дата", "Сумма", "Тип", "Счёт", "Категория", "Комментарий"]
    assert body["total_rows"] == 2
    assert body["created_at"]

    batch = db_session.get(ImportBatch, body["id"])
    assert batch is not None
    assert batch.file_format == "csv"
    assert batch.encoding == "utf-8-sig"
    assert batch.delimiter == ";"
    rows = list(
        db_session.scalars(
            select(ImportRow)
            .where(ImportRow.import_batch_id == body["id"])
            .order_by(ImportRow.row_number.asc())
        ).all()
    )
    assert len(rows) == 2
    assert rows[0].raw_data["Сумма"] == "450,00"
    assert rows[1].raw_data["Комментарий"] == ""


def test_upload_csv_endpoint_rejects_non_csv_file_with_422(client: TestClient) -> None:
    response = client.post(
        "/api/v1/imports/upload",
        files={"file": ("report.xlsx", b"fake excel content", "application/octet-stream")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_FILE_FORMAT"


def test_upload_csv_endpoint_rejects_missing_file_with_422(client: TestClient) -> None:
    response = client.post("/api/v1/imports/upload")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_imports_upload_openapi_documents_error_response() -> None:
    schema = app.openapi()
    upload_op = schema["paths"]["/api/v1/imports/upload"]["post"]
    ref = (
        upload_op["responses"]["422"]["content"]["application/json"]["schema"]["$ref"]
    )
    assert ref == "#/components/schemas/ErrorResponse"


def test_map_csv_endpoint_returns_200_and_persists_mapping(
    client: TestClient,
    db_session: Session,
) -> None:
    account_service = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    card = account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    food = category_service.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )

    csv_bytes = (
        "Дата;Сумма;Тип;Счёт;Категория;Комментарий\r\n"
        '2026-12-01;"450,00";expense;Сбер;Еда;Обед\r\n'
        '2026-12-02;"500,00";expense;Тинькофф;Неизвестная;\r\n'
    ).encode("utf-8-sig")

    upload_resp = client.post(
        "/api/v1/imports/upload",
        files={"file": ("statement.csv", csv_bytes, "text/csv")},
    )
    assert upload_resp.status_code == 201
    batch_id = upload_resp.json()["id"]

    map_resp = client.post(
        f"/api/v1/imports/{batch_id}/mapping",
        json={
            "column_mapping": {
                "date": "Дата",
                "amount": "Сумма",
                "operation_type": "Тип",
                "account": "Счёт",
                "category": "Категория",
                "comment": "Комментарий",
            },
            "account_mapping": {"Сбер": card.id},
            "category_mapping": {"Еда": food.id},
        },
    )

    assert map_resp.status_code == 200
    body = map_resp.json()
    assert body["id"] == batch_id
    assert body["file_name"] == "statement.csv"
    assert body["import_status"] == "previewed"
    assert body["total_rows"] == 2
    assert body["account_mapping"] == {"Сбер": card.id}
    assert body["category_mapping"] == {"Еда": food.id}
    assert body["unmatched_accounts"] == ["Тинькофф"]
    assert body["unmatched_categories"] == ["Неизвестная"]

    batch = db_session.get(ImportBatch, batch_id)
    assert batch is not None
    assert batch.import_status == "previewed"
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
        "categories": {"Еда": food.id},
    }


def test_map_csv_endpoint_returns_404_for_missing_batch(client: TestClient) -> None:
    response = client.post(
        "/api/v1/imports/999999/mapping",
        json={
            "column_mapping": {
                "date": "Дата",
                "amount": "Сумма",
                "operation_type": "Тип",
                "account": "Счёт",
                "category": "Категория",
            }
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "IMPORT_BATCH_NOT_FOUND"


def test_map_csv_endpoint_rejects_missing_column_with_422(client: TestClient) -> None:
    upload_resp = client.post(
        "/api/v1/imports/upload",
        files={
            "file": (
                "statement.csv",
                "Дата,Сумма,Тип,Счёт,Категория\n2026-12-01,100,expense,Карта,Еда\n".encode(),
                "text/csv",
            )
        },
    )
    assert upload_resp.status_code == 201
    batch_id = upload_resp.json()["id"]

    response = client.post(
        f"/api/v1/imports/{batch_id}/mapping",
        json={
            "column_mapping": {
                "date": "НетТакойКолонки",
                "amount": "Сумма",
                "operation_type": "Тип",
                "account": "Счёт",
                "category": "Категория",
            }
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_COLUMN_MAPPING"


def test_imports_mapping_openapi_documents_error_responses() -> None:
    schema = app.openapi()
    mapping_op = schema["paths"]["/api/v1/imports/{batch_id}/mapping"]["post"]
    for status_code in ("404", "422"):
        ref = mapping_op["responses"][status_code]["content"]["application/json"]["schema"]["$ref"]
        assert ref == "#/components/schemas/ErrorResponse"


def test_imports_preview_commit_and_get_endpoints_flow(
    client: TestClient,
    db_session: Session,
) -> None:
    account_service = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    category_service.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )

    csv_bytes = (
        "Дата;Сумма;Тип;Счёт;Категория;Комментарий\r\n"
        "2026-12-01;350;expense;Карта;Продукты;Обед\r\n"
        "2026-12-01;350;expense;Карта;Продукты;Дубль\r\n"
        "bad-date;100;expense;Карта;Продукты;Ошибка\r\n"
    ).encode()

    upload_resp = client.post(
        "/api/v1/imports/upload",
        files={"file": ("flow.csv", csv_bytes, "text/csv")},
    )
    assert upload_resp.status_code == 201
    batch_id = upload_resp.json()["id"]

    map_resp = client.post(
        f"/api/v1/imports/{batch_id}/mapping",
        json={
            "column_mapping": {
                "date": "Дата",
                "amount": "Сумма",
                "operation_type": "Тип",
                "account": "Счёт",
                "category": "Категория",
                "comment": "Комментарий",
            }
        },
    )
    assert map_resp.status_code == 200

    preview_resp = client.get(
        f"/api/v1/imports/{batch_id}/preview",
        params={"row_status": "valid", "limit": 10, "offset": 0},
    )
    assert preview_resp.status_code == 200
    preview_body = preview_resp.json()
    assert preview_body["summary"]["total_rows"] == 3
    assert preview_body["summary"]["valid"] == 1
    assert preview_body["summary"]["duplicate"] == 1
    assert preview_body["summary"]["error"] == 1
    assert preview_body["total"] == 1
    assert len(preview_body["rows"]) == 1
    assert preview_body["rows"][0]["row_status"] == "valid"

    commit_resp = client.post(f"/api/v1/imports/{batch_id}/commit")
    assert commit_resp.status_code == 200
    commit_body = commit_resp.json()
    assert commit_body["import_status"] == "partial"
    assert commit_body["summary"]["imported"] == 1
    assert commit_body["summary"]["duplicate"] == 1
    assert commit_body["summary"]["error"] == 1

    get_resp = client.get(f"/api/v1/imports/{batch_id}")
    assert get_resp.status_code == 200
    get_body = get_resp.json()
    assert get_body["id"] == batch_id
    assert get_body["file_name"] == "flow.csv"
    assert get_body["file_format"] == "csv"
    assert get_body["encoding"] == "utf-8"
    assert get_body["delimiter"] == ";"
    assert get_body["import_status"] == "partial"
    assert get_body["summary"]["imported"] == 1
    assert get_body["column_mapping"] is not None


def test_imports_missing_endpoints_openapi_document_error_responses() -> None:
    schema = app.openapi()
    paths = schema["paths"]

    checks = [
        ("/api/v1/imports/{batch_id}/preview", "get"),
        ("/api/v1/imports/{batch_id}/commit", "post"),
        ("/api/v1/imports/{batch_id}", "get"),
    ]
    for path, method in checks:
        operation = paths[path][method]
        for status_code in ("404", "422"):
            ref = (
                operation["responses"][status_code]["content"]["application/json"]["schema"][
                    "$ref"
                ]
            )
            assert ref == "#/components/schemas/ErrorResponse", (
                f"{method.upper()} {path} missing ErrorResponse for {status_code}"
            )
