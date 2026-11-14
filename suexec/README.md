# suexec

Run a program as **root**, using the setuid bit instead of `sudo`.

```
suexec <program> [args...]
```

```sh
./suexec id                  # program is looked up in $PATH
./suexec /bin/ls -la /var/db # absolute paths work too
./suexec killall -9 somejob
```

It is not a shell: the program is `exec`'d directly, so shell syntax
(redirection, `|`, `&&`, globbing, ...) does not apply. Use
`./suexec /bin/sh -c '...'` if you need that.

## build

```sh
./build.sh
```

which is:

```sh
/usr/bin/clang -Os -fno-stack-protector suexec.c -o suexec
sudo chown root:wheel suexec && sudo chmod 4755 suexec
```

The `chown`/`chmod 4755` step is what makes it work: `git` does not store
ownership or setuid bits, so after a fresh clone the binary has to be
re-flagged, and it must live on a filesystem that supports setuid (not on
exFAT/SMB/other network or external volumes).

## notes

- The setuid bit only grants a root *effective* uid, so the program also
  promotes the real uid/gid (`setgid(0)`, `setgroups(0, NULL)`, `setuid(0)`)
  before `exec`. That way `getuid()`-based root checks pass as well.
- Anything invoked through it genuinely runs as root, with no password
  prompt and no audit trail. Keep it out of shared/writable directories.
