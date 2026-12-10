# negentropy

negentropy is a set of checks against the decay of a codebase that agents and people change.

![negentropy runs its checks on a codebase and returns the findings as a checklist](docs/negentropy.svg)

```
pipx install git+https://github.com/milanofthe/negentropy
negentropy
```

The command checks the whole codebase and prints the findings as a checklist. Each check is defined
in a YAML file, which also contains the message that explains how to fix a finding. The built-in
checks are in [src/negentropy/checks](src/negentropy/checks). A repository can add its own checks in
the same format.

The report lists the findings in the order in which they are best fixed, in phases from removing
code to cleaning up comments. For a codebase with many findings, `negentropy next` shows only the
phase to fix next.

Every report of the codebase starts with the terms of the work. A finding is resolved by the change
that its message describes. A change that only hides the code from the check does not resolve it,
and a finding that cannot be resolved is left in place and reported to the owner of the repository.

negentropy reads its configuration from `negentropy.toml` at the root of the repository. All keys are
optional.

```toml
public = ["src/api/**"]
constants = ["**/constants.rs"]
library = ["**/src/**"]
markdown = ["docs/**"]
exempt = ["vendor/**"]
rules = ["tools/checks"]
off = ["attribution"]
characters = "\u00e4\u00f6\u00fc\u00df"

[budget]
"crates/solver/src/**" = 18250
"python/src/**" = 4120

[imports]
rayon = ["crates/runtime/src/par.rs"]
"std::thread" = ["crates/runtime/src/**"]
numpy = ["**"]

[duplicate]
similar_tokens = 120

[allow]
environment = ["NO_COLOR"]

[[reported]]
check = "environment"
match = '^src/pool\.rs: .*SOLVER_THREADS'
reason = "The host application sets the variable, so it is part of the interface of the library."
```

The files under `constants` are the constants modules of the codebase. Without the key, these are the
files `constants.rs`, the Python files whose name ends in `constants.py`, such as `_constants.py`,
and the files in a directory `constants`. In a constants module a doc comment may stay on a constant,
a static or a function, also outside the paths under `public`, so that the measurement or the
derivation stands next to the value.

The table `budget` states how many code lines each group of paths may have, where a group is a glob.
A code line is a line of Rust, Python, JavaScript, TypeScript or Svelte that is not blank, not a
comment and not test code. The check `budget` fails where a group has more code lines than its
budget, and also where it has fewer, so that a change that removes lines lowers the budget in the
same change. `negentropy budget` lowers every budget to the count of its group and never raises one.
A higher budget is an edit of negentropy.toml by the owner.

The table `imports` lists the dependencies of the codebase. Each key is the prefix of an import path,
and its value lists the globs of the paths whose code may import it, which is where the module lives
that wraps the dependency. The check `imports` reports a Rust or Python import or a qualified path in
Rust code outside the paths of its entry. The longest key that matches applies, and a key matches
whole segments, so that `std::thread` covers `std::thread::spawn` but not `std::threads`. The check
also reports a dependency in `Cargo.toml` or `pyproject.toml` without a key, unless it is a crate or
package of the codebase itself. Names compare with hyphens read as underscores, and a renamed crate
needs a key under the name that the code imports. A Python dependency compares by its distribution
name, so a distribution with another import name, such as pyyaml with the module yaml, needs a key
for each of the two names. Test code is not checked, and without the table the check reports nothing.

The check `duplicate` reads Rust, Python, TypeScript, JavaScript and Svelte. It reports a function
that is identical to another one except for the names of its variables and has at least `tokens`
tokens (25). It also reports a function or a stretch of code with at least `similar_tokens` tokens
(80) of which the fraction `similar` (0.9) agrees with another place. A stretch does not cross the
start or the end of a function. Other names of variables and other line breaks do not hide a copy.
Comments are left out, and a string counts as one token. It also reports a struct with named fields,
a class with annotated fields, an interface or an object type that has at least `fields` fields (3)
of which the fraction `similar` agrees in name and type with the fields of another one. Code under
`examples` is not checked. The table `duplicate` sets other values for the four numbers.

An entry under `allow` is a regular expression for one check. A finding of that check is not
reported if the expression matches its path followed by its source line, for example
`src/sinks.rs: let color = std::env::var_os("NO_COLOR");`. Exceptions belong in this file and not
in the code, so that the owner of the file decides about them.

An entry `[[reported]]` is the answer to a finding that cannot be resolved as its message describes,
or to a check that is wrong about the code. The expression under `match` is read like an entry
under `allow`. A reported finding does not fail the check, and every report lists it with its
reason until the owner has it fixed, corrects the check or moves the entry to `allow`. An entry
that matches no finding is itself a finding. Whoever works on the code may add an entry under
`reported`, while entries under `allow` and `exempt` are the decision of the owner.

`negentropy changes REVISION` lists the changes since a revision that pass every check and can still
hide a problem: tests that were removed, bounds and tolerances of tests that changed, new functions
that resemble an existing one, new
suppressions of lints and tests, more code inside macro definitions, more unsafe code, new dependencies and
the first import of a dependency in a crate or package, and new or wider exceptions in
negentropy.toml, such as a higher budget. The command never fails. Its list is for the review of a pull request,
where each of these changes needs a reason.

`negentropy changes` also asks about abstractions that are new since the revision and have at most
one use outside of test code, because such an abstraction adds indirection that no second use needs.
It lists a Rust trait with at most one `impl ... for`, where an impl inside a `macro_rules` body
counts as well, and a TypeScript interface with methods that at most one class implements. It lists
a Rust function that only passes its parameters in the same order to another function and has at
most one caller, unless it is a method of a trait impl, an FFI function, a constructor of a tuple
struct or a variant, or a public function that delegates to a field. It also lists a Python
parameter with a default that no call overrides by keyword or by position. The parameters of a
class are those of its `__init__` or the fields of a dataclass, a call of `cls` or `type(self)`
calls the enclosing class, and a keyword of `dataclasses.replace` counts for every class. Python
code under `public` is left out because its callers are outside the repository, and without the
key `public` the whole codebase counts as public. For each of these abstractions the author of the
change names its second use or inlines it.

negentropy runs in two places. It installs no hooks and never runs by itself.

- In CI before a merge, add the step `uses: milanofthe/negentropy@v1.20.0` after a checkout with
  `fetch-depth: 0`. On a pull request the step checks against the base branch, and on a push against
  the commit before the push, so that it fails only if a check has more findings than there. It
  writes the report and the list of `negentropy changes` to the summary of the run.
- By hand in a checkout, `negentropy check` reports the whole codebase. `negentropy check --against
  origin/main` passes if no check has more findings than at that revision, so that a cleanup can
  proceed in steps. `negentropy commits origin/main..HEAD` checks the commit messages of a branch
  before it is pushed. `negentropy text FILE` checks a text before it is posted, for example a pull
  request description, an issue comment or the text of a slide, and `negentropy text -` reads the
  text from standard input. It also runs outside a repository.

The checks of text find characters outside ASCII, an AI tool named as an author, a colon in place of a
verb and a sentence that gives software a will or a memory. Code blocks, tables, headings, block
quotes, inline code and text in double quotes are not checked for the last two.

negentropy is released under the MIT license.
