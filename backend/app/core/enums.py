from enum import StrEnum


class AccountType(StrEnum):
    BANK_CARD = "bank_card"   # Банковский счёт / карта
    CASH = "cash"             # Наличные
    SAVINGS = "savings"       # Накопительный счёт


class CategoryType(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"


class OperationType(StrEnum):
    OPENING_BALANCE = "opening_balance"
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"


class PeriodType(StrEnum):
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"


class ReconciliationStatus(StrEnum):
    MATCHED = "matched"
    DISCREPANCY = "discrepancy"


class ImportBatchStatus(StrEnum):
    UPLOADED = "uploaded"
    MAPPED = "mapped"
    PREVIEWED = "previewed"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ImportRowStatus(StrEnum):
    PENDING = "pending"
    VALID = "valid"
    ERROR = "error"
    DUPLICATE = "duplicate"
    IMPORTED = "imported"
    SKIPPED = "skipped"


class DynamicsGranularity(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"