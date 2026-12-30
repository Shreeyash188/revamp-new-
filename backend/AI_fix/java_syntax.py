"""Local Java grammar adapter. Does not compile or execute project code."""


def java_parser():
    from tree_sitter import Language, Parser
    import tree_sitter_java

    return Parser(Language(tree_sitter_java.language()))
