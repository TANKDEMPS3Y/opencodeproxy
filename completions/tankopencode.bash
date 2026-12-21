# bash completion for tankopencode

_tankopencode() {
    local cur prev opts
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    opts="--type --host --port --username --password-stdin --no-auth --no-test
          --test-target --opencode --shared --yes -y --no-remember --plain
          --dry-run --verbose --version --help -h"

    case "$prev" in
        --type)
            COMPREPLY=( $(compgen -W "socks5 http" -- "$cur") )
            return 0
            ;;
        --opencode)
            COMPREPLY=( $(compgen -f -- "$cur") )
            return 0
            ;;
        --password-stdin|--no-auth|--no-test|--shared|--yes|-y|--no-remember|--plain|--dry-run|--verbose|--version|--help|-h)
            return 0
            ;;
    esac

    if [[ "$cur" == -* ]]; then
        COMPREPLY=( $(compgen -W "$opts" -- "$cur") )
    fi
}

complete -F _tankopencode tankopencode
