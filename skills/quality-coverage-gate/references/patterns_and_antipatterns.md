# Patterns, Anti-Patterns & Style Checklist

## Universal Anti-Patterns to Eliminate

1. **Duplicated Logic:** Extract shared helpers, decorators, or base utilities instead of copying blocks across handlers or commands.
2. **Sprawling `if/elif` Chains:** Replace repetitive conditional branches with declarative mappings/tables or Strategy dispatch.
3. **Magic Numbers & Hidden Globals:** Name domain constants explicitly; pass state/dependencies via arguments or constructors (Dependency Injection).
4. **Weak Typing:** Avoid untyped `Any` / `any` where concrete types, `Protocol`, `TypedDict`, or generics apply.
5. **Blocking I/O in Async Paths:** Never call synchronous/blocking network, sleep, or file I/O inside `async` functions without offloading.
6. **Silent Exception Swallowing:** Never use bare `except Exception: pass` without explicit recovery, structured logging, or user-visible error reporting.
7. **Brittle Over-Mocking:** Test real domain objects and data structures; mock only external host runtimes, UI frameworks, or network boundaries.

## Software Design Patterns (Simplicity First / YAGNI)

- **Prefer simple functions and small cohesive modules** over premature class hierarchies.
- **Composition over Inheritance:** Assemble behavior via small composed helpers rather than deep inheritance trees.
- **Core vs. Glue Separation:** Keep pure domain/math/planning logic in framework-agnostic modules; keep host/UI adapters thin.
- **Apply GoF Patterns When Justified:**
  - *Strategy / Dispatch Table:* Swappable algorithms or per-variant UI/behavior configs.
  - *Factory:* Constructing typed domain objects or command handlers cleanly.
  - *Adapter / Facade:* Wrapping messy external/host APIs behind a clean internal interface.
  - *Command / Observer:* Decoupling UI events and undoable actions.
