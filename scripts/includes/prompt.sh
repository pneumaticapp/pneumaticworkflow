#!/bin/bash
# Interactive input for the setup scripts. Sourced, not executed.
# Needs print_error from output.sh, source that file first.

# Prints the input without terminal escape sequences and without leading and
# trailing whitespace or control characters, e.g. those added by bracketed
# paste or a Windows line ending.
#
# Arguments:  $1 - raw input
# Output:     the cleaned input on stdout, no trailing newline
# Example:
#   strip_invisible $'\e[200~  abc\r'    # stdout: abc
strip_invisible() {
    local s
    # Remove ANSI/VT escape sequences (e.g. bracket paste mode: \e[200~ ... \e[201~)
    s=$(printf '%s' "$1" | sed 's/\x1b\[[0-9;?]*[A-Za-z~]//g')
    # Remove leading and trailing whitespace and control characters (CR, BOM, etc.)
    s=$(printf '%s' "$s" | LC_ALL=C sed 's/^[[:space:][:cntrl:]]*//; s/[[:space:][:cntrl:]]*$//')
    printf '%s' "$s"
}

# Reads one line from stdin into the named variable, cleaned by strip_invisible.
# Exits the script on EOF (Ctrl+D or closed input): inside `if` and `while`
# conditions set -e does not apply, so a failing read would otherwise loop.
#
# Arguments:  $1 - name of the variable to set, $2 - prompt text
# Side effects: sets the variable named by $1; on EOF prints an error and exits with 1
# Example:
#   prompt_value _answer "Enter number (1-2): "
#   # user types "  2 " -> _answer=2
prompt_value() {
    local _input
    if ! IFS= read -r -p "$2" _input; then
        echo ""
        print_error "Input aborted, nothing was saved for this step."
        exit 1
    fi
    printf -v "$1" '%s' "$(strip_invisible "$_input")"
}

# Asks a yes/no question until the answer is y, yes, n or no (any case).
#
# Arguments:  $1 - question; " [y/n]: " is appended
# Returns:    0 for yes, 1 for no; exits the script on EOF (see prompt_value)
# Example:
#   if ask_yes_no "Enable the MCP connector?"; then ...
#   # prompt: Enable the MCP connector? [y/n]:
#   # "Y" or "yes" -> 0, "n" -> 1, "maybe" -> error message and the question again
ask_yes_no() {
    local _answer
    while true; do
        prompt_value _answer "$1 [y/n]: "
        case "$_answer" in
            [Yy]|[Yy][Ee][Ss]) return 0 ;;
            [Nn]|[Nn][Oo])     return 1 ;;
            *) print_error "Please answer yes (y) or no (n)." ;;
        esac
    done
}
