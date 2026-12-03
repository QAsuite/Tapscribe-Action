# Tapscribe Run

Run your [Tapscribe](https://tapscribe.qasuite.org) tests from GitHub Actions: Android app tests on your team's phones
and emulators, and website tests in cloud browsers. The job passes or fails with the run. On pull requests, a comment
shows what failed and where.

```yaml
- uses: QAsuite/Tapscribe-Action@v1
  with:
    server: ${{ vars.TAPSCRIBE_SERVER }}
    token: ${{ secrets.TAPSCRIBE_TOKEN }}
    project: my-app
    suite: Smoke
    apk: app/build/outputs/apk/release/app-release.apk
```

It works with Tapscribe's hosted app and with your company's own Tapscribe Server.

## Setup

1. In your Tapscribe project, open **CI tokens › New token**. Tick **Start and report runs** and **Read run results**
   (and **Read tests**, if you choose tests by name).
2. In GitHub, open **Settings › Secrets and variables › Actions**:
   - add the token as the secret `TAPSCRIBE_TOKEN`;
   - add your Tapscribe address as the variable `TAPSCRIBE_SERVER`, e.g. `https://app.tapscribe.qasuite.org`.
3. Add the step to a workflow after your build. For pull request comments, give the workflow
   `permissions: pull-requests: write`.

## What it does

1. Uploads the build, if you give one, and starts the suite or tests.
2. Prints the run's link and its progress: waiting for a device, running step 4 of 12, and so on.
3. Passes or fails the step with the run. Failed tests are marked in the log, and the job summary lists every test.
4. **On pull requests:** comments when the run fails, with each failed test, the step it failed at and the error. The
   same comment is updated on later pushes, and turns green when the tests pass.
5. Keeps the JUnit XML and the full result as a workflow artifact.

Screenshots of every step are on the run's page in Tapscribe, linked from the log, the summary and the comment.

If the workflow is cancelled, or the run takes longer than `timeout`, the action stops the run.

## Examples

**Android: build, upload and run on the team's lab phones**

```yaml
name: UI tests
on: [pull_request]
permissions:
  contents: read
  pull-requests: write
jobs:
  tapscribe:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: ./gradlew assembleRelease
      - uses: QAsuite/Tapscribe-Action@v1
        with:
          server: ${{ vars.TAPSCRIBE_SERVER }}
          token: ${{ secrets.TAPSCRIBE_TOKEN }}
          project: my-app
          suite: Smoke
          apk: app/build/outputs/apk/release/app-release.apk
          pool: lab
```

**Website: run against the preview deployment in cloud browsers**

```yaml
      - uses: QAsuite/Tapscribe-Action@v1
        with:
          server: ${{ vars.TAPSCRIBE_SERVER }}
          token: ${{ secrets.TAPSCRIBE_TOKEN }}
          project: my-site
          suite: Checkout
          browser: cloud
          engine: firefox
          screen: iphone
          variables: |
            base_url=${{ steps.deploy.outputs.url }}
            TEST_PASSWORD
        env:
          TEST_PASSWORD: ${{ secrets.TEST_PASSWORD }}     # a line with just a NAME takes its value from the environment
```

**Use the result in later steps**

```yaml
      - id: ui
        uses: QAsuite/Tapscribe-Action@v1
        with: { server: ..., token: ..., project: my-app, suite: Smoke }
        continue-on-error: true
      - run: echo "Tapscribe ${{ steps.ui.outputs.status }}: ${{ steps.ui.outputs.failed }} of ${{ steps.ui.outputs.tests }} failed, ${{ steps.ui.outputs.run-url }}"
```

## Inputs

| Input | |
|---|---|
| `server`, `token`, `project` | **Required.** Your Tapscribe address, a CI token (as a secret), and the project key. |
| `suite` | A suite, by name or id. |
| `tests` | Tests, by name or id, one per line (instead of, or narrowing, the suite). |
| `run-id` | Wait for this run instead of starting one. |
| `apk` | An app build to upload first and run on. |
| `build-id` / `latest-build` / `channel` | Run on an earlier build, the newest build, or the newest build in a channel. |
| `pool` / `serial` | Only devices of runners in this pool, or only this device. |
| `browser` / `engine` / `screen` | Web tests: `cloud` or a computer's runner id; `chrome`, `firefox` or `webkit`; a screen such as `desktop`, `tablet`, `iphone`, `android` or `1024x768`. |
| `variables` | Values for this run only, one `NAME=VALUE` per line. A line with just `NAME` takes the value from the environment. |
| `priority` | -10 to 10; higher goes first in the queue. |
| `wait` | `false`: start the run and move on. |
| `timeout` | Seconds to wait before stopping the run (default 3600). |
| `comment-on-pr` | `failures` (default), `always` or `never`. |
| `upload-results` | `false`: don't keep the JUnit XML and result as an artifact. |
| `github-token` | For comments; defaults to the workflow's token. |

## Outputs

`run-id`, `run-url`, `status` (`passed`, `failed`, `stopped`, `interrupted` or `timed out`), `tests`, `failed`, and
`junit` (the JUnit XML file's path, for test-report actions).

## Security

- **Inputs:** every input reaches the action through environment variables, never a shell command, so a suite name
  or variable value can't run as a command.
- **What it downloads:** a small command line program, `tapscribe_ci.py`, from your own Tapscribe server, using your
  CI token, so it always matches your server.
- **Where it connects:** only to your Tapscribe server and, for comments, to the GitHub API.
- **The token:** masked in the log. A CI token only works for its own project, and you can revoke it in Tapscribe at
  any time.
- **Pull requests from forks** get a read-only GitHub token, so the action can't comment on them. It logs a warning
  and the result is unchanged. Don't pass your Tapscribe token to workflows that run code from forks.

Exit codes: 0 passed, 1 failed, 2 couldn't start (for example a wrong token, project or suite), 3 timed out.
