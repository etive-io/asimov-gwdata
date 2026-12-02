"""
Helpers shared by the ``asimov gw`` commands.
"""


def split_list(value):
    """
    Split a comma-separated option value into its entries.

    Surrounding whitespace is stripped, and blank entries (from a trailing
    comma or a doubled comma) are dropped, so they are never looked up as
    an event or analysis called ``""``.
    """
    return [item.strip() for item in (value or "").split(",") if item.strip()]
