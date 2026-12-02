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


def with_dependencies(repo, selected, include=True):
    """
    Add the analyses that ``selected`` need, and report what was added or
    couldn't be.

    Args:
        repo: The AsimovDataRepository.
        selected: ``(label, path)`` pairs for the analyses the user chose.
        include: If False, only warn about missing dependencies.

    Returns:
        ``(label, path)`` pairs to apply, dependencies first.
    """
    import click

    labels = {path: name for name, path in selected}
    ordered, notes = repo.resolve_dependencies([path for _, path in selected])
    for level, message in notes:
        if level == "warning":
            click.echo(click.style(f"Warning: {message}", fg="yellow"))
        elif include:
            click.echo(message)
    if not include:
        added = [path for path, needed_by in ordered if needed_by is not None]
        if added:
            click.echo(click.style(
                "Warning: not adding dependencies (--no-dependencies): "
                + ", ".join(p.stem for p in added),
                fg="yellow",
            ))
        return list(selected)
    return [(labels.get(path, path.stem), path) for path, _ in ordered]
