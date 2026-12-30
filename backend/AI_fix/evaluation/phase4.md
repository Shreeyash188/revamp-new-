# Phase 4 guidance evaluation

## Selector scope

Edition 1 contains 30 records. Each of the five profiles covers file handling,
database queries, deserialization, input validation, secrets and output encoding.
The release lines below define selection boundaries for this application. They
do not indicate whether a vendor still maintains a release.

| Profile | Recognized releases | Validation namespace |
| --- | --- | --- |
| Plain Java | 8, 11, 17, 21, 25 | Existing Java validators |
| Spring Framework | 5.3 | javax |
| Spring Framework | 6.0, 6.1, 6.2 | jakarta |
| Spring Boot | 2.7 | javax |
| Spring Boot | 3.0 through 3.5 | jakarta |

The selector treats Boot and Framework as separate version families. If a JDK
is supplied, the older Spring profiles allow 8, 11, 17 or 21. Framework 6.0 and
Boot 3.0 or 3.1 require 17 in this initial table. Other 6.x and 3.x records
accept 17 or 21. Unknown or incompatible combinations stay generic.

Maven discovery covers explicit parent and dependency versions and simple
local property references in the module containing src/main/java or
src/test/java. It cannot evaluate Gradle, Maven profiles, inherited properties,
arbitrary parent trees or effective dependency graphs. The source selector has
priority over optional discovery. Missing time or read slots leave the generic
guidance available. The feature does not add a database column or API field.

## Paired offline checks

Run python -m pytest -q backend/AI_fix/tests/test_phase4.py from the repository root.
The six topic fixtures use the same synthetic Java source and scripted edit
within each pair. All six selected the expected specialized prompt when enabled.
All six used generic guidance when disabled. The resulting diffs and check
statuses agreed in all six pairs. The scanner uses a fixture rule and the Java
parser checks syntax. No project compilation or live provider was involved.
This comparison cannot measure real-world patch correctness or first-attempt
improvement. Independent review and a held-out provider comparison remain open.

## Reference checks

The [Spring Framework release matrix](https://github.com/spring-projects/spring-framework/wiki/Spring-Framework-Versions)
and the [Boot 2.7](https://docs.spring.io/spring-boot/docs/2.7.18/reference/html/getting-started.html)
and [Boot 3.5](https://docs.spring.io/spring-boot/3.5/system-requirements.html)
requirements informed the profile boundaries. The [Spring validation reference](https://docs.spring.io/spring-framework/reference/core/validation/beanvalidation.html)
documents validation integration.

The file and query guidance draws on [Java Path](https://docs.oracle.com/en/java/javase/17/docs/api/java.base/java/nio/file/Path.html),
[MultipartFile](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/web/multipart/MultipartFile.html),
[PreparedStatement](https://docs.oracle.com/en/java/javase/17/docs/api/java.sql/java/sql/PreparedStatement.html)
and [JdbcTemplate](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/jdbc/core/JdbcTemplate.html).

The remaining guidance uses [Spring PropertyResolver](https://docs.spring.io/spring-framework/docs/6.2.x/javadoc-api/org/springframework/core/env/PropertyResolver.html)
and OWASP guidance on [deserialization](https://cheatsheetseries.owasp.org/cheatsheets/Deserialization_Cheat_Sheet.html),
[secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
and [output encoding](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html).
