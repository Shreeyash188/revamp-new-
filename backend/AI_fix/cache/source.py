"""Read immutable related files at most once per authorized request."""


def once(reader):
    seen = {}

    def read(path):
        if path not in seen:
            seen[path] = reader(path)
        return seen[path]

    return read
