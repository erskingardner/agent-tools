# Kotlin and Android specifics

How the general rules in [SKILL.md](../SKILL.md) and
[CAMPAIGN.md](../CAMPAIGN.md) map onto Gradle projects with Kotlin on the JVM
and Android. How the tools behave was checked with Gradle 9.9, the Android
plugin 9.5, JUnit 4.13 and 6.1, coroutines 1.11, Robolectric 4.18 and
Kover 0.9.

## Count what ran

- Gradle skips a test task whose inputs did not change (`UP-TO-DATE`,
  `FROM-CACHE`). `--rerun` behind the task's name runs that task again.
- A file that a test opens itself (a document, a JSON file, a source file) is
  no input unless the build script declares it. Change it, and the task stays
  up to date. Declare it: `inputs.file(...)` on the test task.
- `--tests` without a match fails the build, separately for each module. Name
  the module: `./gradlew :app:testDebugUnitTest --tests '*Foo*'`.
- JUnit Jupiter leaves out, without a word, a `@Test` function that is
  `private` or returns a value: `fun loads() = runBlocking { ...; result }`.
  Use a block body or `runTest`. JUnit 4 reports both as errors.
- `build/test-results/<task>/TEST-*.xml` lists every test of the last run with
  its time.

## Seams

Test-only surface in Kotlin looks like: `@VisibleForTesting`, `internal` or
`open` for the sake of a test, `BuildConfig.DEBUG` branches, `var` singletons
that tests replace, and test code in `src/debug`. Prefer a constructor
parameter with the production value as its default: the dispatcher, the clock,
the store, the transport.

## Junk patterns, Kotlin forms

- Vacuous negatives: `assertFailsWith<Exception>`,
  `assertThrows(Exception::class.java)`, `runCatching { ... }.isFailure`.
- Negatives before the work ran:
  - in `runTest`, a launched coroutine starts only when the test suspends or
    calls `runCurrent()` or `advanceUntilIdle()`. The latter stops as soon as
    only work of `backgroundScope` is left. For that, call `runCurrent()`, and
    before it `advanceTimeBy(<the delay>)` if the work is delayed:
    `advanceTimeBy` alone stops just short of what is due at the new time;
  - in Robolectric, work posted to the main looper waits for
    `shadowOf(Looper.getMainLooper()).idle()`.
- Assertions nobody waits for: a failure inside `Thread { }` or in a scope that
  the test does not own (`CoroutineScope(Dispatchers.Default).launch`) does not
  fail this test. With coroutines-test on the classpath, the next `runTest`
  fails instead, with `UncaughtExceptionsBeforeTest`. Run alone, that one
  passes. The `Suppressed:` lines of its trace name the culprit.
- Mocks supplying the behavior: relaxed mocks, and
  `unitTests.isReturnDefaultValues = true`. With it every Android method
  returns null, 0 or false, so `assertFalse(TextUtils.isEmpty(name))` always
  passes. Use Robolectric, or keep Android out of the class.
- Identity copiers: equality and `copy` of a `data class`, generated
  serializers.
- Unread snapshots: images recorded anew (`recordRoborazzi...`,
  `recordPaparazzi...`) that nobody looked at.
- Source readers that cannot fail: `substringAfter(marker)` returns the whole
  text when the marker is gone. Fail when the marker is missing.
- Real time: `delay` on `Dispatchers.IO` or `Default`, which `runTest` does not
  skip, and `Thread.sleep`, which in `runBlocking` blocks the very coroutine
  the test waits for. Inject the dispatcher.
- Dead tests: `@Ignore`, `@Disabled`, an `assumeTrue` that never holds in CI,
  and `androidTest` classes that CI only compiles.

## Cost

- The first Robolectric test of a process takes seconds, and each further SDK
  level in `@Config(sdk = [...])` takes them again. Logic without Android
  belongs in a plain JVM test.
- An instrumented test needs a reason a JVM cannot give: the real keystore, a
  codec, process death, the system UI.
- `connected<Variant>AndroidTest` runs on every connected device, and then
  uninstalls the app, which deletes its data. Use an emulator of your own.
  Never run it on a device with data that somebody needs.

## Validation

```sh
./gradlew :<module>:test<Variant>UnitTest --tests '*Foo*'   # Kotlin on the JVM: :<module>:test
./gradlew :<module>:compile<Variant>AndroidTestKotlin       # do the instrumented tests still build?
```

Places that name tests: `--tests` filters and shard lists in workflows,
`filter { excludeTestsMatching(...) }` in build scripts (a stale name
excludes nothing), `-Pandroid.testInstrumentationRunnerArguments.class=...`,
and lists of tests that own screenshots.

## Baseline

```sh
SCRATCH=<your scratch directory>
./gradlew :<module>:test<Variant>UnitTest --rerun --continue \
  > "$SCRATCH/<module>-baseline.log" 2>&1; echo "exit=$?"
cp -R <module>/build/test-results "$SCRATCH/<module>-results"
```

Copy the results before the next run: a filtered run deletes those of the
other classes. Count `src/test`, `src/androidTest` and `src/main` separately.
A build unit is a module's test task.

## Coverage

- Kover: `./gradlew :<module>:koverXmlReport<Variant>`, or
  `koverLog<Variant>` for the total. Leave out `<Variant>` in a module that is
  not Android. A red test means no report.
- To compare a suite with its keeper, put the filter into the same call, and
  the report covers those tests only:
  `./gradlew :<module>:test<Variant>UnitTest --tests '*Foo*' :<module>:koverXmlReport<Variant>`.
- The Android plugin's own report (`enableUnitTestCoverage = true`,
  `create<Variant>UnitTestCoverageReport`) shows 0% for code that only
  Robolectric tests run. Kover counts it. With the plugin, set this in the
  `android` block first:

```kotlin
testOptions.unitTests.all {
    it.extensions.configure<JacocoTaskExtension> {
        isIncludeNoLocationClasses = true
        excludes = listOf("jdk.internal.*")
    }
}
```
