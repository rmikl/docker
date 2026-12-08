#!/bin/sh
# GIT_ASKPASS helper: supplies HTTPS git credentials fresh from $GH_TOKEN on
# every prompt, so the token never lands on disk (deepseek-harness pattern).
# Username is irrelevant for PAT auth; the x-access-token placeholder keeps
# git happy.
case "$1" in
  Username*) echo "x-access-token" ;;
  Password*) echo "${GH_TOKEN:-}" ;;
esac