---
name: library-first
description: >-
  Enforces the Library-First protocol to prevent reinventing the wheel.
  Searches existing standard libraries, canonical utilities, and ecosystem
  libraries before writing custom code, helper functions, data structures, or
  CLI wrappers. Use before implementing new utility logic, helpers, parsers, or
  services, or during code review.
---

# Library-First Protocol

Never reinvent the wheel. Before writing custom parsing logic, data structures,
concurrency primitives, or CLI helpers from scratch, execute the **5-step
Pre-Implementation Discovery Protocol**.

## 5-Step Pre-Implementation Discovery Protocol

1. **Abstract Capability**: Define precisely what primitive is needed (e.g., "robust async retry with exponential backoff", "TOML configuration parsing", "streaming JSON parser").
2. **Language Stdlib**: Check the programming language standard library first (`pathlib`, `urllib.request`, `dataclasses`, `functools`, `unittest`, `json`, `logging`, `tempfile`).
3. **Adopted Ecosystem Libraries**: Check established open-source community libraries already used in the project or ecosystem (e.g., `requests`, `pydantic`, `pytest`, `click`).
4. **Repo Search**: Search existing modules, helpers, and utilities within the repository to avoid duplicate implementations.
5. **Official SDKs/Clients over CLI Shell-Outs**: Use official programmatic SDKs or robust client libraries rather than shelling out to fragile command-line binaries (e.g., use `gitpython` or python subprocess with explicit argument arrays instead of parsing shell pipelines).

---

## Language Examples & Comparison

### Python

| Anti-Pattern (Reinvention) | Library-First (Canonical Standard / Ecosystem) |
| :--- | :--- |
| Writing a custom recursive directory walker with regex and manual path string manipulation. | `pathlib.Path.rglob()` or `os.walk()` combined with `fnmatch`. |
| Writing a custom argument parser or string token splitter. | `argparse` stdlib module or `click`. |
| Writing a custom INI/JSON/YAML configuration validator with manual regex parsing. | `json` stdlib module or `pydantic`. |

```python
# Before (Reinvention): Custom recursive finder and validator
import os, re

def find_config_files(root_dir):
    matches = []
    for root, dirs, files in os.walk(root_dir):
        for f in files:
            if re.match(r"^config_.*\.json$", f):
                matches.append(os.path.join(root, f))
    return matches

# After (Library-First): Standard library pathlib
from pathlib import Path

def find_config_files(root_dir: str | Path) -> list[Path]:
    return sorted(Path(root_dir).rglob("config_*.json"))
```

### TypeScript / JavaScript

| Anti-Pattern (Reinvention) | Library-First (Canonical Standard / Ecosystem) |
| :--- | :--- |
| Writing custom URL query parameter encoding/decoding logic. | `URL` and `URLSearchParams` built-in APIs. |
| Writing a custom deep object merge or clone utility. | `structuredClone()` or established utilities. |
| Writing manual async retry loops with `setTimeout`. | Robust ecosystem retry libraries. |

```typescript
// Before (Reinvention): Manual URL parameter builder
function buildQuery(base: string, params: Record<string, string>): string {
  const parts = [];
  for (const k of Object.keys(params)) {
    parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(params[k]));
  }
  return base + "?" + parts.join("&");
}

// After (Library-First): Built-in URLSearchParams API
function buildQuery(base: string, params: Record<string, string>): string {
  const url = new URL(base);
  url.search = new URLSearchParams(params).toString();
  return url.toString();
}
```

### Go

| Anti-Pattern (Reinvention) | Library-First (Canonical Standard / Ecosystem) |
| :--- | :--- |
| Writing a custom string splitting/templating utility. | `strings`, `text/template`, or `path/filepath`. |
| Writing a custom HTTP client wrapper with manual connection pooling. | `net/http` standard library. |

```go
// Before (Reinvention): Manual path joining and extension checking
func isJsonFile(dir, filename string) bool {
    path := dir + "/" + filename
    if len(path) > 5 && path[len(path)-5:] == ".json" {
        return true
    }
    return false
}

// After (Library-First): Standard library filepath and strings
import (
    "path/filepath"
    "strings"
)

func IsJsonFile(dir, filename string) bool {
    fullPath := filepath.Join(dir, filename)
    return strings.HasSuffix(strings.ToLower(fullPath), ".json")
}
```

### Java

| Anti-Pattern (Reinvention) | Library-First (Canonical Standard / Ecosystem) |
| :--- | :--- |
| Writing custom file reading helper loops with byte arrays. | `Files.readString(Path, StandardCharsets.UTF_8)` or `Files.readAllLines()`. |
| Writing custom concurrency latches or thread pools. | `java.util.concurrent` (`CompletableFuture`, `Executors`). |

```java
// Before (Reinvention): Manual byte buffer file reading
public String readFile(String filePath) throws IOException {
    File file = new File(filePath);
    FileInputStream fis = new FileInputStream(file);
    byte[] data = new byte[(int) file.length()];
    fis.read(data);
    fis.close();
    return new String(data, "UTF-8");
}

// After (Library-First): Standard java.nio.file APIs
public String readFile(Path filePath) throws IOException {
    return Files.readString(filePath, StandardCharsets.UTF_8);
}
```

---

## 8-Point Anti-Reinvention Self-Audit & Code Review Checklist

1. **Stdlib Check**: Did I verify whether Python `pathlib`/`json`, JS `URLSearchParams`, Go `path/filepath`, or Java `java.nio` already provide this capability?
2. **Ecosystem Check**: If stdlib is insufficient, is there a standard open-source library already adopted in project dependencies (`pyproject.toml`, `package.json`, `go.mod`, `pom.xml`)?
3. **Duplication Check**: Did I search the existing codebase to ensure an identical or similar helper does not already exist?
4. **No Custom Parsers**: Am I avoiding writing custom regex-based parsers for structured formats (JSON, TOML, CSV, URLs, semantic versions)?
5. **No Shell-Out Wrappers**: Am I using official SDKs or direct API clients instead of shelling out to command-line tools and parsing text output?
6. **No Primitive Obsession**: Am I leveraging standard collection types and data classes rather than inventing custom data structures for simple maps or tuples?
7. **Robust Error Handling**: Do standard library functions handle edge cases (unicode encoding, missing files, permission errors) out of the box without fragile custom error guards?
8. **Test Simplicity**: Does adopting standard library primitives result in cleaner, more maintainable unit tests with fewer mocked subsystems?
