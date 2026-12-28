"""Sums that are worked out and not guessed: a small language model gets '17 times 23' wrong and sounds sure of it."""
import ast
import re
from fractions import Fraction

_WORDS = [  # (as it is said, as it is written)
    (r"\b(?:multiplied by|times|x)\b|[×*]", "*"), (r"\b(?:divided by|over)\b|[÷:]", "/"), (r"\b(?:plus|and then add)\b", "+"), (r"\b(?:minus|less)\b|−", "-"),
    (r"\bto the power of\b|\^", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3")]
_ASK = re.compile(r"^(?:hey |ok(?:ay)? )?(?:luk[, ]+)?(?:(?:what(?:'s| is| are| does)|how much (?:is|are)|calculate|compute|work out|tell me|can you (?:calculate|work out))[:, ]+)?(?:the )?", re.I)
_END = re.compile(r"(?:\s+(?:equals?|make|be|please|sir))+$|\s*=$", re.I)
_N = r"(\d+(?:\.\d+)?)"


def _value(node: ast.AST) -> Fraction:
    match node:
        case ast.Expression():
            return _value(node.body)
        case ast.Constant(value=int() | float()):
            return Fraction(str(node.value))
        case ast.UnaryOp(op=ast.USub()):
            return -_value(node.operand)
        case ast.BinOp():
            a, b = _value(node.left), _value(node.right)
            match node.op:
                case ast.Add():
                    return a + b
                case ast.Sub():
                    return a - b
                case ast.Mult():
                    return a * b
                case ast.Div():
                    return a / b
                case ast.Pow() if b.denominator == 1 and abs(b) <= 40 and abs(a) <= 10**6:
                    return a ** int(b)
    raise ValueError("not a sum")


def _digits(text: str) -> str:
    """1,000 and 1.000 are a thousand, 2,5 is two and a half."""
    text = re.sub(r"(?<=\d)[,.](?=\d{3}(?:\D|$))(?<!\b0[,.])", "", text)
    return re.sub(r"(?<=\d),(?=\d)", ".", text)


_SMALL = {w: n for line in ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen",)
          for n, w in enumerate(line.split())}
_TENS = {w: n * 10 for line in ("twenty thirty forty fifty sixty seventy eighty ninety",) for n, w in enumerate(line.split(), 2)}


def _figures(text: str) -> str:
    """'twenty three' becomes 23."""
    ones = {w: n for w, n in _SMALL.items() if 0 < n < 10}
    text = re.sub(rf"\b({'|'.join(_TENS)})[ -]({'|'.join(ones)})\b", lambda m: str(_TENS[m[1]] + ones[m[2]]), text)
    words = {**_SMALL, **_TENS}
    return re.sub(rf"\b(?:{'|'.join(sorted(words, key=len, reverse=True))})\b", lambda m: str(words[m[0]]), text)


def result(text: str) -> Fraction | None:
    """What the sum in these words comes to, or None if they are not a sum and nothing else."""
    said = _digits(re.sub(r"\s+", " ", text).strip(" .!?").lower())
    said = _figures(_END.sub("", _ASK.sub("", said)).strip(" ,?"))
    said, roots = re.subn(rf"(?:the )?square root of {_N}", lambda m: _root(m[1]), said)
    if roots and re.fullmatch(r"\d+(?:\.\d+)?", said):
        return Fraction(said)
    said = re.sub(rf"{_N}\s*(?:%|per ?cent) of {_N}", r"(\1/100*\2)", said)
    said = re.sub(rf"\bhalf of {_N}", lambda m: f"({m[1]}/2)", said)
    for spoken, sign in _WORDS:
        said = re.sub(spoken, sign, said)
    if not re.fullmatch(r"[\d.\s()+*/-]{3,80}", said) or not re.search(r"\d\s*\)*\s*[-+*/]", said) or re.search(r"\d\s+\d", said):
        return None
    if re.fullmatch(r"\d+(?:\s*[-/.]\s*\d+){1,2}", said) and " " not in said:  # 24/7 and 28-12-2026
        return None
    try:
        return _value(ast.parse(re.sub(r"\b0+(?=\d)", "", said).strip(), mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
        return None


def _root(number: str) -> str:
    from math import isqrt
    n = int(float(number))
    return str(isqrt(n)) if isqrt(n) ** 2 == float(number) else f"{float(number) ** 0.5:.4f}"


def spoken(value: Fraction) -> str:
    if value.denominator == 1:
        return f"{int(value):,}"
    text = f"{float(value):,.2f}".rstrip("0").rstrip(".")
    return text if Fraction(text.replace(",", "")) == value else f"about {text}"


def answer(sum: str) -> str:
    if (value := result(sum)) is None:
        return "I can't make a sum of that, sir."
    line = spoken(value)
    return f"{line[0].upper()}{line[1:]}, sir."
