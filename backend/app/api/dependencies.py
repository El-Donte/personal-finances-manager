from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories.account_repo import AccountRepository
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.import_repo import ImportRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.transfer_repo import TransferRepository
from app.services.account_service import AccountService
from app.services.analytics_service import AnalyticsService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService
from app.services.import_service import ImportService
from app.services.operation_service import OperationService
from app.services.reconciliation_service import ReconciliationService
from app.services.transfer_service import TransferService

DbSession = Annotated[Session, Depends(get_db)]


def get_account_repository(db: DbSession) -> AccountRepository:
    return AccountRepository(db)


def get_operation_repository(db: DbSession) -> OperationRepository:
    return OperationRepository(db)


def get_category_repository(db: DbSession) -> CategoryRepository:
    return CategoryRepository(db)


def get_transfer_repository(db: DbSession) -> TransferRepository:
    return TransferRepository(db)


def get_reconciliation_repository(db: DbSession) -> ReconciliationRepository:
    return ReconciliationRepository(db)


def get_budget_repository(db: DbSession) -> BudgetRepository:
    return BudgetRepository(db)


def get_import_repository(db: DbSession) -> ImportRepository:
    return ImportRepository(db)


def get_analytics_repository(db: DbSession) -> AnalyticsRepository:
    return AnalyticsRepository(db)


def get_account_service(
    db: DbSession,
    account_repo: Annotated[AccountRepository, Depends(get_account_repository)],
    operation_repo: Annotated[OperationRepository, Depends(get_operation_repository)],
) -> AccountService:
    return AccountService(db=db, repo=account_repo, operation_repo=operation_repo)


def get_category_service(
    db: DbSession,
    category_repo: Annotated[CategoryRepository, Depends(get_category_repository)],
) -> CategoryService:
    return CategoryService(db=db, repo=category_repo)


def get_budget_service(
    db: DbSession,
    budget_repo: Annotated[BudgetRepository, Depends(get_budget_repository)],
    category_service: Annotated[CategoryService, Depends(get_category_service)],
) -> BudgetService:
    return BudgetService(
        db=db,
        repo=budget_repo,
        category_service=category_service,
    )


def get_operation_service(
    db: DbSession,
    operation_repo: Annotated[OperationRepository, Depends(get_operation_repository)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
    category_service: Annotated[CategoryService, Depends(get_category_service)],
    budget_service: Annotated[BudgetService, Depends(get_budget_service)],
) -> OperationService:
    return OperationService(
        db=db,
        repo=operation_repo,
        account_service=account_service,
        category_service=category_service,
        budget_service=budget_service,
    )


def get_transfer_service(
    db: DbSession,
    transfer_repo: Annotated[TransferRepository, Depends(get_transfer_repository)],
    operation_repo: Annotated[OperationRepository, Depends(get_operation_repository)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
) -> TransferService:
    return TransferService(
        db=db,
        repo=transfer_repo,
        operation_repo=operation_repo,
        account_service=account_service,
    )


def get_reconciliation_service(
    db: DbSession,
    reconciliation_repo: Annotated[
        ReconciliationRepository, Depends(get_reconciliation_repository)
    ],
    account_service: Annotated[AccountService, Depends(get_account_service)],
) -> ReconciliationService:
    return ReconciliationService(
        db=db,
        repo=reconciliation_repo,
        account_service=account_service,
    )


def get_import_service(
    db: DbSession,
    import_repo: Annotated[ImportRepository, Depends(get_import_repository)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
    category_service: Annotated[CategoryService, Depends(get_category_service)],
    budget_service: Annotated[BudgetService, Depends(get_budget_service)],
) -> ImportService:
    return ImportService(
        db=db,
        repo=import_repo,
        account_service=account_service,
        category_service=category_service,
        budget_service=budget_service,
    )


def get_analytics_service(
    analytics_repo: Annotated[AnalyticsRepository, Depends(get_analytics_repository)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
    budget_service: Annotated[BudgetService, Depends(get_budget_service)],
    operation_service: Annotated[OperationService, Depends(get_operation_service)],
) -> AnalyticsService:
    return AnalyticsService(
        repo=analytics_repo,
        account_service=account_service,
        budget_service=budget_service,
        operation_service=operation_service,
    )
