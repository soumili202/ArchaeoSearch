def clean_text(value: str | None) -> str | None:
    """Clean up text fields by stripping whitespace and normalizing spaces."""
    if value is None:
        return None
    # Strip leading/trailing whitespace and normalize internal whitespace
    text = " ".join(value.split())
    if len(text) == 0:
        return None
    return text

def clean_list(value: list[str] | None) -> list[str]:
    """Clean up list fields by stripping whitespace and normalizing spaces."""
    if value is None:
        return []
    # Strip leading/trailing whitespace and normalize internal whitespace for each item
    cleaned_list = [" ".join(item.split()) for item in value if item.strip()]
    return cleaned_list  