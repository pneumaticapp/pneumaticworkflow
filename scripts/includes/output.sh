#!/bin/bash
# Colored console output for the setup scripts. Sourced, not executed.

RED='\033[0;31m'
ORANGE='\033[0;33m'
GREEN='\033[0;32m'
NC='\033[0m'

# Prints a message in red to stdout: errors and rejected input.
#
# Arguments:  $1 - message; escape sequences such as \n are interpreted (echo -e)
# Example:
#   print_error "Please enter 1 or 2."
#   # stdout: \033[0;31mPlease enter 1 or 2.\033[0m  (shown in red)
print_error()   { echo -e "${RED}$1${NC}"; }

# Prints a message in orange to stdout: warnings and manual steps the user must take.
#
# Arguments:  $1 - message; escape sequences such as \n are interpreted (echo -e)
# Example:
#   print_warning "Exiting. Edit .env manually."
#   # stdout: \033[0;33mExiting. Edit .env manually.\033[0m  (shown in orange)
print_warning() { echo -e "${ORANGE}$1${NC}"; }

# Prints a message in green to stdout: progress and successful steps.
#
# Arguments:  $1 - message; escape sequences such as \n are interpreted (echo -e)
# Example:
#   print_info "Done"
#   # stdout: \033[0;32mDone\033[0m  (shown in green)
print_info()    { echo -e "${GREEN}$1${NC}"; }
