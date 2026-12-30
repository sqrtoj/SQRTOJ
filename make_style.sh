#!/bin/sh
set -eu

cd "$(dirname "$0")"

node scripts/check-package-installed.js postcss postcss-cli sass autoprefixer

cleanup() {
  cp resources/vars-default.scss resources/vars.scss
  rm -rf sass_processed
}
trap cleanup EXIT

build_style() {
  echo "Creating $1 style..."
  rm -rf sass_processed
  cp "resources/vars-$1.scss" resources/vars.scss
  npx sass --style=compressed --no-source-map resources:sass_processed
  # Page styles consume the active theme's CSS variables and contain no asset paths.
  if [ "$1" = default ]; then
    npx postcss sass_processed/attempt.css sass_processed/authoring.css sass_processed/auth.css sass_processed/blog.css \
      sass_processed/contest.css sass_processed/organization-picker.css sass_processed/problem.css sass_processed/problem-data.css \
      sass_processed/ranking.css sass_processed/solution.css sass_processed/source-diff.css \
      sass_processed/staff-datetime.css sass_processed/staff-ticket.css sass_processed/status.css sass_processed/submission.css sass_processed/ticket.css \
      sass_processed/users.css --no-map --use autoprefixer -d resources/pages
  fi
  if [ "$1" = default ] || [ "$1" = summer-default ]; then
    npx postcss sass_processed/administration.css sass_processed/resolver-screen.css --no-map --use autoprefixer -d "$2"
  fi
  npx postcss sass_processed/style.css sass_processed/martor-description.css sass_processed/select2-dmoj.css --no-map --verbose --use autoprefixer -d "$2"
}

build_style 'default' 'resources'
build_style 'dark' 'resources/dark'

# Summer is the classic green/blue palette, preserved as a selectable alternate.
build_style 'summer-default' 'resources/summer'
build_style 'summer-dark' 'resources/summer/dark'
