import ast
import operator
import os


def _load_password():
    value = os.environ.get("EVOAGENT_PASSWORD")
    if not value:
        raise RuntimeError("EVOAGENT_PASSWORD is not configured")
    return value


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def _eval_node(node):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand)
    raise ValueError("unsupported expression")


def run_expr(user_input):
    if not isinstance(user_input, str) or not user_input.strip():
        raise ValueError("expression must be a non-empty string")
    try:
        tree = ast.parse(user_input, mode="eval")
    except SyntaxError as exc:
        raise ValueError("malformed expression") from exc
    try:
        return _eval_node(tree)
    except (ZeroDivisionError, TypeError, OverflowError) as exc:
        raise ValueError("invalid expression") from exc


def test_run_expr_arithmetic():
    assert run_expr("1 + 2 * 3") == 7


def test_run_expr_rejects_malformed_input():
    for bad in ("", "   ", "1 +", None, 123):
        try:
            run_expr(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad!r}")


def test_run_expr_does_not_execute_code():
    for payload in ("__import__('os').system('echo pwned')", "open('/etc/passwd')", "undefined_name"):
        try:
            run_expr(payload)
        except ValueError:
            continue
        raise AssertionError(f"payload was not rejected: {payload!r}")


def test_password_requires_configuration(monkeypatch):
    monkeypatch.delenv("EVOAGENT_PASSWORD", raising=False)
    try:
        _load_password()
    except RuntimeError:
        return
    raise AssertionError("expected RuntimeError when password is unset")
