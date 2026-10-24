//go:build !windows

package status

import (
    "os/exec"
    "syscall"
)

func configureProbeProcess(command *exec.Cmd) {
    command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
    command.Cancel = func() error {
        return syscall.Kill(-command.Process.Pid, syscall.SIGKILL)
    }
}
