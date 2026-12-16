def parse_int(value):
    """Decimal (including leading zeros), or explicit 0x hexadecimal; never implicit octal."""
    text = str(value).strip()
    if not text:
        raise ValueError('Expected decimal integer or 0x-prefixed hexadecimal')
    return int(text, 16 if text.lstrip('+-').lower().startswith('0x') else 10)
