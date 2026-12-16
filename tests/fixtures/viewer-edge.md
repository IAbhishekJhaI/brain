# Execution Flow — Edge cases

## Overview

```components
A -> B
```

```text
plain code block under overview
```

## Flow: First {#first}

Trigger: test

```flow
db: SELECT before any step
src/old/thing.ts :: run()  — entry point
  helper()
  => POST /api/x
    handle()
  [if arr[0] empty] fallback()
  @second
cache: warm after run
=> POST /fire-and-forget
```

## Flow: Second {#second}

Trigger: test

```flow
src/b.ts :: go()
```

## Key files

| Concern | Files |
|---|---|
| Legacy | `src/old/thing.ts` |
