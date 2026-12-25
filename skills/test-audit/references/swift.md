# Swift specifics

How the general rules in [SKILL.md](../SKILL.md) and
[CAMPAIGN.md](../CAMPAIGN.md) map onto Swift packages and Xcode projects that
use Swift Testing, XCTest or both. How the tools behave was checked with
Xcode 27.2.

## Count what ran

`xcodebuild` exits 0 when a filter matches nothing, so a green run proves
nothing until you know how many tests it ran. A filter matches nothing when

- the suite is misspelled, or given by the display name from `@Suite("...")`
  instead of its type name;
- a Swift Testing function stands there without its parentheses. Write
  `Suite/keeps()` or `Suite/cuts(limit:)`. XCTest methods work either way.

The same mistakes in `-skip-testing:` skip nothing. In a test plan, a plain
list (`"skippedTests" : ["Suite"]`) only reaches XCTest classes. Swift Testing
needs the form with objects:
`"skippedTests" : { "suites" : [{ "name" : "Suite" }] }`.

The log is no proof: it counts each framework on a line of its own, and a
parallel run has no such line. Ask the result bundle, whose path must be new:

```sh
SCRATCH=<your scratch directory>
xcodebuild test -scheme <scheme> -destination '<destination>' \
  -derivedDataPath "$SCRATCH/dd" -resultBundlePath "$SCRATCH/run.xcresult" \
  '-only-testing:<TestTarget>/<SuiteType>/<function>()'
xcrun xcresulttool get test-results summary --path "$SCRATCH/run.xcresult" |
  jq '{result, totalTestCount, failedTests, skippedTests}'
```

`swift test --filter <regex>` exits 0 without a match too, but warns. It
prints one count for XCTest (`Executed ...`) and one for Swift Testing (`Test
run with ...`), which includes skipped tests.

## Seams

Test-only surface in Swift looks like: `...ForTesting` members, `#if DEBUG`
code that only tests reach, `static var` closures that tests replace, and
production code that asks whether it runs under test. Prefer, in this order:

1. logic moved out of the view or manager into a pure function or type;
2. an initializer parameter with the production value as its default: a
   clock, a transport, a folder, a `UserDefaults`;
3. a `@TaskLocal` where no initializer reaches.

Tests that run at the same time share a `static var`. An `await` that only
exists in Debug builds changes the order of events, so the test proves a
different program.

## Junk patterns, Swift forms

- Vacuous negatives: `XCTAssertThrowsError(try f())` that ignores the error,
  or `#expect(throws: (any Error).self)`. Name it:
  `#expect(throws: ParseError.empty) { ... }`.
- Tests that never run, and never say so: an XCTest method that is `private`,
  takes a parameter or returns a value; a function without `@Test`;
  `@Test(arguments:)` over an empty collection, which counts as skipped.
  `zip` drops what is left over of the longer collection.
- Assertions nobody waits for: `#expect` inside `Task { }` or a callback.
  Await the work, and count callbacks with `confirmation`.
- Waits that give up quietly: after `try? await waitUntil { ... }` the test
  goes on as if the state had come. A timeout has to throw or record an issue.
- Sleep-to-settle: `Task.sleep`, `RunLoop.current.run(until:)`. An inverted
  `XCTestExpectation` takes its whole timeout on every run.
- Identity copiers: memberwise initializers, synthesized `Equatable` and
  `Codable`, layout numbers (`#expect(Style.padding == 16)`). Stored keys and
  wire names are contracts.
- Layer replays: tests of one-line functions that pass a call on to generated
  bindings.
- String catalogs and property lists: checking them needs no app. Move it to a
  script in the lint job.
- Dead tests: `.disabled`, `XCTSkip` or `.enabled(if:)` with a condition that
  no CI job meets.

## Cost

- A test bundle with a host application launches the app first, even when the
  filter matches nothing. The launch code runs against the app's own
  container and counts as covered. Keep logic in a package or framework whose
  tests need no host.
- Swift Testing runs tests side by side in one process, so times from an
  ordinary run include waiting for the others. Measure with
  `-parallel-testing-enabled NO` or `swift test --no-parallel`: with either,
  Swift Testing too runs one test after the other.
- `.serialized` orders the tests of its own suite only. Give each test its own
  state: a temporary folder, `UserDefaults(suiteName:)`, never `.standard` or
  the real keychain.
- A time limit includes the time a test waits at a gate that limits how many
  run at once. Do not combine the two.
- A run that hangs: `-test-timeouts-enabled YES
  -maximum-test-execution-time-allowance 60` names the test, in both
  frameworks, and carries on with the others. For `swift test`, use
  `.timeLimit(.minutes(1))`.

## Validation

- Build again after every change to production code, also after taking a
  mutation back: `test-without-building` runs whatever was built last.
- Runs at the same time need a `-derivedDataPath` each, and a simulator each
  (`xcrun simctl create <name> <device type>`). In a shared folder they mix
  their coverage without a warning.
- Places that name tests: `*.xctestplan`, `SkippedTests` in `*.xcscheme`, and
  `-only-testing` and `-skip-testing` in workflows and scripts.

## Baseline

```sh
xcodebuild test -scheme <scheme> -testPlan <the plan CI uses> \
  -destination '<destination>' -derivedDataPath "$SCRATCH/dd" \
  -enableCodeCoverage YES -resultBundlePath "$SCRATCH/baseline.xcresult" \
  > "$SCRATCH/baseline.log" 2>&1; echo "exit=$?"
xcrun xcresulttool get test-results tests \
  --path "$SCRATCH/baseline.xcresult" > "$SCRATCH/tests.json"
```

Leave out `-testPlan` if the scheme has none, and set
`-parallel-testing-enabled` as CI does: some tests fail only beside others.
If they ran side by side, take the times from a second run with
`test-without-building`, `-parallel-testing-enabled NO` and a result bundle of
its own.

Each `Test Case` node has a `nodeIdentifier`, a `result` and
`durationInSeconds`. A build unit is a test bundle with its host app.

## Coverage

```sh
xcrun xccov view --report --json "$SCRATCH/baseline.xcresult"   # per file and function
xcrun xccov view --archive --json "$SCRATCH/baseline.xcresult"  # per line
```

- A production file that the report does not list was not measured, which is
  not the same as 0%. Either coverage is limited to certain targets
  (`CodeCoverageTargets` in the scheme, `codeCoverage` in the test plan), or
  no target that was built contains the file.
- With a host app, the launch covers lines as well. A run whose filter matches
  nothing shows which. For those lines coverage says nothing about the tests:
  look for an assertion on what they do, or try a mutation.
- For a package, `xcodebuild` reports 0 of 0 lines for the library. Use
  `swift test --enable-code-coverage`, then `swift test --show-codecov-path`
  for the JSON file. Only its files under `Sources/` count.
- To compare a suite with its keeper, run each alone into a result bundle of
  its own.
