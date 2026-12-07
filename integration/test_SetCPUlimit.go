package main

import (
	"fmt"
	"os"
	"os/exec"
	"syscall"
	"time"

	"github.com/OUENWEI/mygobox/sandbox/cg"
	"github.com/OUENWEI/mygobox/sandbox/cpu"
)

func main() {
	// ⚠️ 检查权限：Cgroups 操作通常需要 root 权限
	if os.Geteuid() != 0 {
		fmt.Println("错误: 请使用 sudo 运行此程序 (例如: sudo go run main.go)")
		os.Exit(1)
	}

	// 1. 创建 Cgroup 并限制 CPU 配额为 0.5 个核心 (50000 / 100000)
	// 意味着无论 python 开多少进程，总共只能用半个核的算力
	quota := 50000
	groupName := "mygobox_test_spike"

	cgroupPath, err := cg.CreatPath(groupName)
	if err != nil {
		fmt.Printf("创建 Cgroup 失败: %v\n", err)
		return
	}
	if err := cpu.SetupCgroup(cgroupPath, quota); err != nil {
		fmt.Printf("配置 Cgroup 失败: %v\n", err)
		return
	}
	// 确保程序退出时清理 Cgroup
	defer cg.CleanCgroup(cgroupPath)
	fmt.Printf("✅ Cgroup 创建成功: %s (配额: %d/100000 核心)\n", cgroupPath, quota)

	// 2. 准备执行刚才写的 Python 多进程死循环脚本
	// 确保 spike_multi.py 和 main.go 在同一个目录下
	cmd := exec.Command("python3", "test/spike_multi.py")

	// 极其重要：设置独立进程组，方便后面一锅端
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}

	// 把 Python 的输出直接透传到当前终端，方便看它的 print
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr

	// 3. 启动进程
	if err := cmd.Start(); err != nil {
		fmt.Printf("启动 Python 脚本失败: %v\n", err)
		return
	}
	pid := cmd.Process.Pid
	fmt.Printf("🚀 Python 脚本已启动，PID: %d\n", pid)

	// 4. 将 Python 进程放入我们创建的 Cgroup 中
	if err := cpu.AddPidToCgroup(cgroupPath, pid); err != nil {
		fmt.Printf("将 PID 加入 Cgroup 失败: %v\n", err)
		// 如果加不进去，必须杀掉 Python，防止它失控
		_ = syscall.Kill(-pid, syscall.SIGKILL)
		return
	}
	fmt.Println("🔒 已将进程组加入 Cgroup 限制中...")

	// 5. 给你留出 10 秒钟的观察时间
	fmt.Println("--------------------------------------------------")
	fmt.Println("⏳ 正在运行... 请立刻打开另一个终端，输入 top 或 htop 查看 python3 的 CPU 占用率！")
	fmt.Println("如果没有限制，它应该跑满所有核心；如果有 Cgroups 限制，它应该被压在 50% 左右。")
	fmt.Println("10 秒后程序将自动清理并退出...")
	fmt.Println("--------------------------------------------------")

	time.Sleep(10 * time.Second)

	// 6. 清理战场：强杀整个 Python 进程组
	fmt.Println("🛑 时间到，正在强杀 Python 进程组...")
	// 注意：必须用 -pid 杀整个进程组，否则 python 的多进程子进程会变成孤儿
	_ = syscall.Kill(-pid, syscall.SIGKILL)

	// 等待进程完全退出，防止僵尸进程
	_ = cmd.Wait()

	fmt.Println("🎉 测试结束，Cgroup 目录已清理。")
}
