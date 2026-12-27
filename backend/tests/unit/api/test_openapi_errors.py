from app.main import app


def _response_schema_ref(operation: dict, status_code: str) -> str | None:
    response = operation.get("responses", {}).get(status_code)
    if not response:
        return None
    return (
        response.get("content", {})
        .get("application/json", {})
        .get("schema", {})
        .get("$ref")
    )


def test_openapi_uses_error_response_for_api_v1_and_health() -> None:
    schema = app.openapi()
    assert "ErrorResponse" in schema["components"]["schemas"]

    paths = schema["paths"]

    # Every /api/v1/ endpoint uses ErrorResponse for 422
    api_paths = [path for path in paths if path.startswith("/api/v1/")]
    assert api_paths

    for path in api_paths:
        for method, op in paths[path].items():
            assert _response_schema_ref(op, "422") == "#/components/schemas/ErrorResponse", (
                f"{method.upper()} {path} missing ErrorResponse for 422"
            )

    # Check 404 / 409 on key endpoints
    expected_error_refs = [
        ("/api/v1/accounts/{account_id}", "get", "404"),
        ("/api/v1/categories", "post", "409"),
        ("/api/v1/categories/{category_id}", "patch", "409"),
        ("/api/v1/operations", "post", "404"),
        ("/api/v1/operations/{operation_id}", "delete", "404"),
        ("/api/v1/transfers", "post", "404"),
        ("/api/v1/transfers/{transfer_id}", "get", "404"),
        ("/api/v1/transfers/{transfer_id}", "patch", "404"),
        ("/api/v1/transfers/{transfer_id}", "delete", "404"),
        ("/api/v1/budgets/periods", "post", "409"),
        ("/api/v1/budgets/periods/{period_id}/plans", "put", "404"),
        ("/api/v1/budgets/periods/{period_id}/plan-fact", "get", "404"),
        ("/api/v1/reconciliations", "post", "404"),
        ("/api/v1/accounts/{account_id}/reconciliations", "get", "404"),
        ("/api/v1/imports/{batch_id}", "get", "404"),
        ("/health", "get", "503"),
    ]
    for path, method, status_code in expected_error_refs:
        assert (
            _response_schema_ref(paths[path][method], status_code)
            == "#/components/schemas/ErrorResponse"
        ), f"{method.upper()} {path} missing ErrorResponse for {status_code}"
