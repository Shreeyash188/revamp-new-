from backend.AI_fix.verification import apply_edits  # noqa: E402

# Mirrors the real WebGoat nesting: inner catch inside an outer try.
FILE = (
    "class A {\n"
    "  void m() {\n"
    "      try {\n"
    "        Statement st = conn.createStatement();\n"
    "      } catch (SQLException sqle) {\n"
    "        sqle.printStackTrace();\n"
    "        // do nothing\n"
    "      }\n"
    "    } catch (Exception e) {\n"
    "      e.printStackTrace();\n"
    "      // do nothing\n"
    "    }\n"
    "    return;\n"
    "  }\n"
    "}\n"
)


def test_loose_match_regressions(monkeypatch):
    results = []

    # 1. live failure: 8-space line collapsed to 1 space
    p1, e1 = apply_edits(FILE, [{
        "search": " sqle.printStackTrace();\n // do nothing",
        "replace": " // do nothing",
    }])
    results.append(("collapsed to 1 space", p1, e1,
                    e1 is None and "sqle.printStackTrace();" not in p1 and "        // do nothing" in p1))

    # 2. whole dedented block (as the model's 2nd attempt)
    p2, e2 = apply_edits(FILE, [{
        "search": " } catch (SQLException sqle) {\n sqle.printStackTrace();\n // do nothing\n }",
        "replace": " } catch (SQLException sqle) {\n log.warn(\"query failed\", sqle);\n }",
    }])
    results.append(("dedented multi-line block", p2, e2,
                    e2 is None and "sqle.printStackTrace();" not in p2 and "      } catch (SQLException sqle) {" in p2))

    # 3. relative indentation preserved when the model indents uniformly less
    p3, e3 = apply_edits(FILE, [{
        "search": "  } catch (SQLException sqle) {\n    sqle.printStackTrace();\n    // do nothing\n  }",
        "replace": "  } catch (SQLException sqle) {\n    log.warn(\"boom\", sqle);\n    log.debug(\"handled\");\n  }",
    }])
    results.append(("relative indent kept", p3, e3,
                    e3 is None and '      } catch (SQLException sqle) {\n        log.warn("boom", sqle);\n        log.debug("handled");' in p3))

    # 4. ambiguity still rejected
    p4, e4 = apply_edits(FILE, [{"search": " // do nothing", "replace": " // noop"}])
    results.append(("ambiguity rejected", p4, e4, p4 is None and "ambiguous" in (e4 or "") or "unique" in (e4 or "")))

    # 5. exact match used verbatim (no re-indent surprises)
    p5, e5 = apply_edits(FILE, [{
        "search": "      e.printStackTrace();",
        "replace": "      log.error(\"boom\", e);",
    }])
    results.append(("exact match verbatim", p5, e5, e5 is None and '      log.error("boom", e);' in p5))

    assert all(row[-1] for row in results), results
