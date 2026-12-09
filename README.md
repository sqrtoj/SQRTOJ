# SQRTOJ: SQRT Online Judge

As a fork of [DMOJ](https://github.com/DMOJ/online-judge) and [VNOJ](https://github.com/VNOI-Admin/OJ), SQRTOJ serves as [SQRT](https://sqrtoj.edu.vn)'s official online judge and hosts its programming contests.

See it live at [sqrtoj.edu.vn](https://sqrtoj.edu.vn/)!

## Features

Check out its features [here](https://github.com/DMOJ/online-judge#features).

## Installation

Refer to the install documentation [here](https://vnoi-admin.github.io/vnoj-docs/#/site/installation). Almost all installation steps remain the same as the docs, but there are several minor differences, including cloning this repo instead of DMOJ's repo.

The legacy aaPanel installer has been retired. For production, set `SQRTOJ_ENV=production`
for the web, bridge, workers, and management commands. Before restarting services,
run `SQRTOJ_ENV=production python manage.py check --deploy` with the deployed
configuration. Set `DEBUG=False`, configure `ALLOWED_HOSTS`, and generate separate
random values for `SECRET_KEY`, `EVENT_DAEMON_SUBMISSION_KEY`, and
`EVENT_DAEMON_CONTEST_KEY` in your private settings. Coordinate key changes across
services. Rotating the signing key can invalidate sessions and signed links.

### Additional installation steps

- You **have to** define `DMOJ_PROBLEM_DATA_ROOT` in `local_settings.py`, which should be the path to the directory that contains your problems' tests.

- Regarding disabling full-text search, please read [this issue](https://github.com/VNOI-Admin/OJ/issues/4) for more information.

- To sync the judge server and the site's cache, change the cache framework (`CACHES`) to `memcached` or `redis` instead of the default (local-memory caching).

- If you use `python3 manage.py loaddata demo`, the home button in the admin dashboard (/admin) links you to `localhost:8081`, there are 2 ways to change that:

  1. You can change that in [demo.json](/judge/fixtures/demo.json)
  2. You can go to the admin page, scroll down to find the `Sites` setting and change `localhost:8081` to your domain.

- To support `testlib.h`, you need to copy [testlib.h](https://github.com/MikeMirzayanov/testlib/blob/master/testlib.h) to `g++`'s include path in the judge server. To speed up compile time, you can also create a precompiled header for `testlib.h`.

## Contributing ![PR's Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat)

Take a look at [our contribution guideline](contributing.md).

Pull requests are welcome as well. Before you submit your PR, please check your code with [flake8](https://flake8.pycqa.org/en/latest/) and format it if needed. There's also `prettier` if you need to format JS code (in `websocket/`).

Translation contributions are also welcome.
