# Run, edit and replay in the browser

Start `./runt dashboard` in the checkout and open <http://127.0.0.1:8765/>. The server uses Python 3's standard library; the browser assets are local. No dashboard software runs on the QNX guest.

1. **Run tests.** Choose **Saved workflow → release.json** to run the example. Or choose **Individual tests → Discover tests**, check the registrations you want, and press **Run**. Discovery reads the actual selected binary; QNX discovery needs one guest boot. Each selected test gets its own independent stage. An optional stress iteration count overrides only stages explicitly typed `stress`, for this run only.
2. **Workflow editor.** Open a file or start a new plan. Set stage IDs, types, name globs, seed, repeats, per-test timeout and overall stage budget. Move stages up or down. Dependencies can follow the previous stage automatically or name earlier stages explicitly. For a diagnostic branch, select the stages to watch and **After a failure**. Save under a new filename to make a copy. The saved file is directly runnable: `./runt workflow workflows/my-workflow.json --dry-run`. Invalid dependency orders are rejected with an explanation.
3. **Results.** Follow pending, building and running states, the latest log output, and each gate's decision. Short stages can finish between screen refreshes. Expand a completed stage for case diagnostics and timings. **Rerun with this seed** starts one execution on the same target, using the recorded test name, type, source and seed, with the original timeout and budget. This replays generated inputs, not scheduling, and uses the current build. A runner or configuration error without a recorded case has a log rather than a replay button.

The dashboard accepts one run or discovery at a time. Refreshing the browser does not interrupt a run. Completed dashboard runs are rediscovered from the report directory on restart. The resolved `plan.json`, offline HTML, JSON, JUnit and stage logs stay under `runt-reports/dashboard/run-*/`. For QNX cases the stage also has a guest serial transcript. An archived run can be rerun directly when its saved runner configuration matches this dashboard; old reports without this metadata can still be compared. See [the workflow contract](workflows.md) for status codes and report semantics.

## Compare runs and keep a regression

Open the newer run in **Results → Compare with another run**, select the baseline and click **Compare runs**. Stage changes include the gate reason. Case changes distinguish a pass becoming a failure from a test simply not executing. Matching uses stage ID, runner, type, source, name and recorded seed; elapsed time is deliberately excluded. Both workflow names and targets are shown. To compare reports from different machines or CLI runs, use `./runt compare OLD_RUN_DIR NEW_RUN_DIR` (or two `summary.json` files). Add `--json` for machine-readable changes.

On a failed case click **Save to workflow** and choose an existing plan or a new filename. **Save regression** appends an independent stage so a failed earlier gate will not suppress the regression. The native stage retains the recorded selectors, seed, timeout and budget. A CTest stage retains the registered name and budget. Saving the same independent stage again does not duplicate it. Run the resulting workflow on the appropriate target and with the same project configured.

## Bring a CMake project

Use CMake/CTest 3.21 or newer. Configure and build your existing project first; runt uses its registered tests. For the included plain-C example:

```sh
cmake -S examples/ctest -B build/ctest-demo
cmake --build build/ctest-demo
./runt dashboard --ctest-build build/ctest-demo
# Or run a mixed native + CTest workflow from the CLI:
./runt workflow workflows/ctest-host.json --ctest-build build/ctest-demo
```

Choose **Host → Individual tests → CTest → Discover tests**. Alternatively, set **Stage runner → CTest** in the editor; leave the exact test name blank for the whole registered suite. `--ctest-config Debug` selects a multi-config build configuration. The build tree and configuration are chosen at dashboard startup. CTest owns test timeouts and its own fixtures; runt enforces the total stage budget and preserves CTest's original JUnit. **Rerun test** selects the exact CTest name (including punctuation). CTest may also run its required fixture setup/cleanup tests; their actual results are reported. CTest has no native runt seed and is host-only here.

## Use QNX from another workstation

On the configured Linux x86_64 build host, from its `runt` checkout:

```sh
. ~/qnx800/qnxsdp-env.sh
./runt dashboard --port 8765
```

On your workstation (replace `user@build-host`):

```sh
ssh -N -L 127.0.0.1:8876:127.0.0.1:8765 user@build-host
```

Open <http://127.0.0.1:8876/> and choose **QNX 8.0 / QEMU**. Workflows and reports on this dashboard belong to the build host. Both ends listen only on loopback. Without a detected Linux SDP environment and QEMU the QNX option is disabled. Missing toolchain packages or guest boot failures are reported as errors. See [QNX setup and evidence](qnx-build-notes.md).

## Try a repeatable failure

Build the intentionally red check fixture and use it on a separate port:

```sh
make check
./runt dashboard --port 8767 --host-binary ./runt_check_cases
```

In **Individual tests**, discover and select `stress / replayable_input`, set **Stress iterations** to `3`, and run. Seed 1 fails; seeds 2 and 3 pass. Click **Rerun with this seed** beside the failure: the new report has one assertion failure at seed 1 and no other executions. For an example where the failure is in the *middle*, save a plan with a stress stage, base seed `0` and three iterations.

`--host-binary` and `--qnx-binary` accept trusted executables linked against this version of runt. Set paths at server startup. `--workflows DIR` changes the editable plans directory and `--out DIR` changes the report parent. Run `./runt dashboard --help` for all options.

For maintainers, `make check` covers the HTTP service with a real fixture. With Python Playwright and its Chromium headless shell installed, `python3 tests/check_dashboard_browser.py` also checks editing, launching and replay through the UI. Add `--qnx-url http://127.0.0.1:8876` to verify live execution and guest serial evidence on a configured dashboard.
