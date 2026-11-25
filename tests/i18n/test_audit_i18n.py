import ast
import pytest
from scripts.audit_i18n import is_valid_string, check_arg

def test_is_valid_string():
    # Valid strings with alphabetic characters
    assert is_valid_string("Hello World") is True
    assert is_valid_string("Test 123") is True
    assert is_valid_string("a") is True

    # Invalid strings (no alphabetic characters)
    assert is_valid_string("12345") is False
    assert is_valid_string("!") is False
    assert is_valid_string("   ") is False
    assert is_valid_string("") is False

    # Non-strings
    assert is_valid_string(123) is False
    assert is_valid_string(None) is False
    assert is_valid_string([]) is False

def test_check_arg_constant_string():
    node = ast.Constant(value="Valid string")
    assert check_arg(node) is True
    
    node_invalid_str = ast.Constant(value="123")
    assert check_arg(node_invalid_str) is False
    
    node_int = ast.Constant(value=123)
    assert check_arg(node_int) is False

def test_check_arg_tr_call():
    # Simulate tr("Hello")
    func_node = ast.Name(id='tr', ctx=ast.Load())
    node = ast.Call(func=func_node, args=[ast.Constant(value="Hello")], keywords=[])
    assert check_arg(node) is False

def test_check_arg_other_call():
    # Simulate foo("Hello")
    func_node = ast.Name(id='foo', ctx=ast.Load())
    node = ast.Call(func=func_node, args=[ast.Constant(value="Hello")], keywords=[])
    # check_arg only validates Constants and safe wrapper `tr`. Other expressions return False.
    assert check_arg(node) is False
