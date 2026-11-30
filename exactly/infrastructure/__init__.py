"""Infrastructure layer: adapters for files, databases and report output.

Each module wraps one technology and translates its exceptions into
``ExactlyError`` subclasses. Nothing here prints or decides exit codes.
"""
