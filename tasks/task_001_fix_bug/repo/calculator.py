from history import CalculatorHistory

_history = CalculatorHistory()

def add(a: float, b: float) -> float:
    result = a + b
    _history.record(f"{a} + {b} = {result}")
    return result

def subtract(a: float, b: float) -> float:
    result = a - b
    _history.record(f"{a} - {b} = {result}")
    return result

def multiply(a: float, b: float) -> float:
    result = a * b
    _history.record(f"{a} * {b} = {result}")
    return result

def divide(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("Cannot divide by zero")
    result = a / b
    _history.record(f"{a} / {b} = {result}")
    return result

def power(base: float, exp: float) -> float:
    result = base ** exp
    _history.record(f"{base} ^ {exp} = {result}")
    return result

def get_history():
    return _history.get_all()

def get_last_n(n: int):
    return _history.get_last_n_results(n)

def clear_history():
    _history.clear()
