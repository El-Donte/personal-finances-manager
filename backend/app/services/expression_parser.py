import ast
import re
from dataclasses import dataclass
from decimal import Decimal, DecimalException, InvalidOperation

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.exceptions import BusinessRuleError, ErrorDetailItem

MAX_EXPRESSION_LENGTH = 200
MAX_AST_NODES = 100
MAX_AMOUNT = Decimal("999999999999.99")

_CHAR_REPLACEMENTS = str.maketrans(
    {
        "×": "*",
        "·": "*",
        "÷": "/",
        ",": ".",
        "\u00a0": " ",
        "\t": " ",
    }
)

ALLOWED_CHARS_RE = re.compile(r"^[0-9.+\-*/() ]+$")


@dataclass
class _EvalState:
    nodes_visited: int = 0


def _expression_error(
    message: str,
    code: str = "INVALID_AMOUNT_EXPRESSION",
    field: str = "amount",
) -> BusinessRuleError:
    return BusinessRuleError(
        code=code,
        message=message,
        details=[ErrorDetailItem(field=field, message=message)],
    )


def _normalize_expression(expression: str) -> str:
    if not isinstance(expression, str):
        raise _expression_error("Сумма должна быть числом или арифметическим выражением.")

    expression = expression.translate(_CHAR_REPLACEMENTS).strip()
    if not expression:
        raise _expression_error("Поле суммы не может быть пустым.")

    if not ALLOWED_CHARS_RE.match(expression):
        raise _expression_error(
            "Выражение содержит недопустимые символы. "
            "Разрешены только числа, скобки и операции +, −, ×, ÷."
        )

    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise _expression_error(
            f"Выражение слишком длинное (максимум {MAX_EXPRESSION_LENGTH} символов)."
        )

    return expression


def _eval_num(node: ast.Constant, source: str) -> Decimal:
    if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
        raise _expression_error("Выражение может содержать только числовые значения.")

    if node.col_offset is None or node.end_col_offset is None:
        raise _expression_error("Не удалось разобрать числовое значение в выражении.")

    raw_token = source[node.col_offset : node.end_col_offset]
    try:
        value = Decimal(raw_token)
    except InvalidOperation as exc:
        raise _expression_error(f"Некорректное число: «{raw_token}».") from exc

    if not value.is_finite():
        raise _expression_error("Число в выражении выходит за допустимые пределы.")

    return value


def _eval_node(node: ast.AST, source: str, state: _EvalState) -> Decimal:
    state.nodes_visited += 1
    if state.nodes_visited > MAX_AST_NODES:
        raise _expression_error("Выражение слишком сложное.")

    if isinstance(node, ast.Expression):
        return _eval_node(node.body, source, state)

    if isinstance(node, ast.Constant):
        return _eval_num(node, source)

    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, source, state)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise _expression_error("Неподдерживаемая унарная операция в выражении.")

    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, source, state)
        right = _eval_node(node.right, source, state)

        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise _expression_error("Деление на ноль недопустимо.", code="DIVISION_BY_ZERO")
            return left / right

        raise _expression_error(
            "Поддерживаются только арифметические операции +, −, ×, ÷ и скобки."
        )

    raise _expression_error("Некорректная конструкция в арифметическом выражении.")


def _validate_bounds(value: Decimal, allow_zero: bool, field: str) -> None:
    if not allow_zero and value <= ZERO_MONEY:
        raise _expression_error(
            "Сумма операции должна быть больше нуля.",
            code="AMOUNT_MUST_BE_POSITIVE",
            field=field,
        )
    if allow_zero and value < ZERO_MONEY:
        raise _expression_error(
            "Сумма не может быть отрицательной.",
            code="AMOUNT_MUST_BE_NON_NEGATIVE",
            field=field,
        )
    if value > MAX_AMOUNT:
        raise _expression_error(
            f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
            code="AMOUNT_TOO_LARGE",
            field=field,
        )


def evaluate_expression(
    expression: str,
    allow_zero: bool = False,
    field: str = "amount",
) -> Decimal:
    expression = _normalize_expression(expression)
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, RecursionError, MemoryError) as exc:
        raise _expression_error(
            "Некорректный синтаксис арифметического выражения.", field=field
        ) from exc

    try:
        raw_value = _eval_node(tree, expression, _EvalState())
    except BusinessRuleError:
        raise
    except (DecimalException, ArithmeticError, RecursionError) as exc:
        raise _expression_error("Не удалось вычислить выражение.", field=field) from exc

    if not raw_value.is_finite():
        raise _expression_error("Результат вычисления выходит за допустимые пределы.", field=field)

    _validate_bounds(raw_value, allow_zero=allow_zero, field=field)

    try:
        result = quantize_money(raw_value)
    except InvalidOperation as exc:
        raise _expression_error("Результат вычисления слишком велик.", field=field) from exc

    _validate_bounds(result, allow_zero=allow_zero, field=field)

    return result
