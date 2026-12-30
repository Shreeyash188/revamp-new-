# Phase 11 local behavior checks

AI Fix compares the enclosing callable when it has a source location and a supported parser. A missing signature or obvious stub fails. Lost parameter use, fewer branches, returns, operations or exception handlers, reversed comparisons and changed sibling functions can request review. A review flag keeps the result unverified even if other checks pass. These are structural clues. They cannot prove that business behavior or dependency versions remain compatible.

## Run a reviewed change locally

Use a trusted project you control and an independently reviewed full replacement source file outside it. From the ReVAMP root in PowerShell, for example

```powershell
python -B -m backend.AI_fix.validation.local --project C:\work\myapp --file src\calc.py --candidate C:\review\calc.py --trust-project-and-edit
```

The CLI runs with your account's permissions. It is **not a sandbox**. Tests, build plugins and the edited code can access the network, your files and local credentials. Never use this command on an untrusted checkout or unreviewed AI output. The web backend does not invoke it.

The runner makes two temporary copies, skipping links, common environment files, virtual environments and Git metadata. Allow enough disk space for both copies including any installed Node packages. Each subprocess has a 120-second timeout. No dependency installation is requested.

- Python uses the current interpreter's pytest with automatic plugin loading disabled. Use an environment with the project dependencies installed. Examples include `src/calc.py` and `tests/test_calc.py`.
- JavaScript and TypeScript use Jest or Vitest in the selected package root. An exact `node --test` package test script selects the built-in Node runner with JUnit reporting. Use a Node version supporting the source language and matching sibling or mirrored names such as `calc.test.ts` or `calc.spec.ts`.
- Java uses installed Java and Maven or Gradle in offline mode with locally cached dependencies. Use the standard module layout with a matching test class under `src/test/java`.
- For a trusted plain JDK project without a build file, place Foo.java and FooTest.java at the project root without package declarations. FooTest needs a main method and a direct assertion such as `assert Foo.apply(-1) == 0;`. The CLI uses javac with annotation processing disabled and runs Java with assertions enabled in a temporary class directory. This fallback is unavailable to the web backend.

A pass needs the same completed focused test identities before and after. A broken baseline, skipped tests, missing reports, changed coverage or a timeout cannot pass. Exit code 0 means the focused comparison passed. Exit code 1 means it failed or was inconclusive. Invalid arguments return 2.

The result is local evidence for manual review. It does not update a web verdict or prove that the tests cover the changed behavior.
