from decimal import Decimal

from fastapi import APIRouter

from app.schemas.dto.operation import EvaluateAmount, EvaluateAmountRequest
from app.services.expression_parser import evaluate_expression

router = APIRouter(prefix="/operations", tags=["operations"])

@router.post("/evaluate-amount", tags=["operations"], response_model=EvaluateAmount, summary="Высчитывание значений операций")
def evaluate_amount(
        payload: EvaluateAmountRequest,
) -> EvaluateAmount:
    amount = evaluate_expression(payload.expression)
    return EvaluateAmount(expression=payload.expression, amount=amount)
