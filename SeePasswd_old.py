import platform
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox

SYSTEM = platform.system()

# ============================================================
#  Subprocess Helper
# ============================================================
def run_cmd(cmd, check=True):
    """Run a subprocess command with consistent settings."""
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=check
    )

# ============================================================
#  Wi-Fi Manager (Cross‑Platform)
# ============================================================
class WifiManager:
    def __init__(self, system):
        self.system = system

        self.clipboard_timer = None

        # Dispatch tables
        self.profile_getters = {
            "Windows": self._list_windows_profiles,
            "Darwin": self._list_macos_profiles,
            "Linux": self._list_linux_profiles,
        }

        self.password_getters = {
            "Windows": self._get_windows_password,
            "Darwin": self._get_macos_password,
            "Linux": self._get_linux_password,
        }

    # ---------------- Public API ---------------- #
    def list_profiles(self):
        try:
            return self.profile_getters[self.system]()
        except KeyError:
            raise RuntimeError(f"Unsupported OS: {self.system}")

    def get_password(self, profile):
        try:
            return self.password_getters[self.system](profile)
        except KeyError:
            raise RuntimeError(f"Unsupported OS: {self.system}")

    # ============================================================
    #  Windows
    # ============================================================
    def _list_windows_profiles(self):
        res = run_cmd(["netsh", "wlan", "show", "profiles"])
        profiles = []
        for line in res.stdout.splitlines():
            if "Profile" in line:
                parts = line.split(":", 1)
                if len(parts) > 1:
                    profiles.append(parts[1].strip().strip('"'))
        return profiles

    def _get_windows_password(self, profile):
        try:
            res = run_cmd(["netsh", "wlan", "show", "profile", profile, "key=clear"])
            for line in res.stdout.splitlines():
                if "Key Content" in line:
                    return line.split(":", 1)[1].strip()
            return None
        except subprocess.CalledProcessError:
            raise RuntimeError("Run as Administrator to view Wi‑Fi passwords.")
        
    def get_wifi_interface(self):
        return self._detect_macos_interface()
        
    def get_current_ip(self):

        if self.system != "Darwin":
            return None

        try:

            iface = self._detect_macos_interface()

            result = run_cmd(
                [
                    "/usr/sbin/ipconfig",
                    "getifaddr",
                    iface
                ],
                check=False
            )

            return result.stdout.strip()

        except Exception:
            return None
    
    def get_connection_status(self):

        if self.system != "Darwin":
            return "Unknown"

        try:

            iface = self._detect_macos_interface()

            result = run_cmd(
                ["ifconfig", iface],
                check=False
            )

            if "status: active" in result.stdout:
                return "🟢 Connected"

            return "🔴 Disconnected"

        except Exception:
            return "Unknown"

    # ============================================================
    #  macOS
    # ============================================================
    def _detect_macos_interface(self):
        """Find the Wi‑Fi interface (en0, en1, etc.)."""
        try:
            res = run_cmd(["/usr/sbin/networksetup", "-listallhardwareports"])
            lines = res.stdout.splitlines()
            for i, line in enumerate(lines):
                if "Wi-Fi" in line or "AirPort" in line:
                    if "Device" in lines[i + 1]:
                        return lines[i + 1].split(":")[1].strip()
        except Exception:
            pass
        return "en0"  # fallback

    def _list_macos_profiles(self):
        iface = self._detect_macos_interface()
        res = run_cmd(["/usr/sbin/networksetup", "-listpreferredwirelessnetworks", iface])
        return [line.strip() for line in res.stdout.splitlines()[1:] if line.strip()]

    def _get_macos_password(self, ssid):

        cmd = [
            "/usr/bin/security",
            "find-generic-password",
            "-D", "AirPort network password",
            "-a", ssid,
            "-w"
        ]

        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True
        )

        if res.returncode == 0:
            return res.stdout.strip()

        raise RuntimeError(
            self._interpret_keychain_error(
                res.stderr,
                ssid
            )
        )
    # ============================================================
    #  Linux
    # ============================================================
    def _list_linux_profiles(self):
        res = run_cmd(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
        return [ln.split(":")[0] for ln in res.stdout.splitlines() if "802-11-wireless" in ln]

    def _get_linux_password(self, profile):
        res = run_cmd(["nmcli", "-s", "-g", "802-11-wireless-security.psk", "connection", "show", profile])
        return res.stdout.strip() or None
    
    def get_current_network(self):

        if self.system != "Darwin":
            return None

        try:

            iface = self._detect_macos_interface()

            result = run_cmd(
                [
                    "/usr/sbin/networksetup",
                    "-getairportnetwork",
                    iface
                ],
                check=False
            )

            text = result.stdout.strip()

            if ":" in text:
                return text.split(":", 1)[1].strip()

        except Exception as e:
            print("ERROR:", e)

        return None

# ============================================================
#  GUI Application
# ============================================================
class WifiPasswordViewer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Wi‑Fi Password Viewer")
        self.geometry("700x800")
        self.minsize(600, 700)
        self.resizable(True, True)

        self.manager = WifiManager(SYSTEM)
        self.all_profiles = []
        self.last_password = None
        self.current_ssid = None
        self.password_visible = False

        self._build_ui()
        self._update_network_info()

        # Delay keyboard shortcut binding until UI is fully built
        self.after(10, self._bind_shortcuts)

        # Load profiles asynchronously
        self._load_profiles_async()
        
    def _update_network_info(self):

        status = self.manager.get_connection_status()
        ip = self.manager.get_current_ip()
        iface = self.manager.get_wifi_interface()

        self.connection_var.set(status)

        self.current_ip_var.set(
            ip if ip else "Unavailable"
        )

        self.interface_var.set(iface)
        

    # ============================================================
    #  UI Construction
    # ============================================================
    def _build_ui(self):
        
        # -----------------------------
        # Menu Bar (File → About, Quit)
        # -----------------------------
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="About", command=self._show_about)
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self._quit_app)

        menubar.add_cascade(label="File", menu=file_menu)

        # macOS uses the global menu bar automatically
        self.config(menu=menubar)
        self.createcommand("tkAboutDialog", self._show_about)

        top = ttk.Frame(self, padding=12)
        top.pack(fill="x")
        ttk.Label(top, text=f"Detected OS: {SYSTEM}", font=("Helvetica", 11, "bold")).pack(anchor="w")

        network_frame = ttk.LabelFrame(
            self,
            text="Current Network",
            padding=10
        )

        network_frame.pack(
            fill="x",
            padx=12,
            pady=5
        )

        self.connection_var = tk.StringVar(value="Checking...")
        self.current_ip_var = tk.StringVar(value="Checking...")
        self.interface_var = tk.StringVar(value="Detecting...")

        ttk.Label(
            network_frame,
            text="Connection:"
        ).grid(row=0, column=0, sticky="w")

        ttk.Label(
            network_frame,
            textvariable=self.connection_var
        ).grid(row=0, column=1, sticky="w")

        ttk.Label(
            network_frame,
            text="IP Address:"
        ).grid(row=1, column=0, sticky="w")

        ttk.Label(
            network_frame,
            textvariable=self.current_ip_var
        ).grid(row=1, column=1, sticky="w")
        
        ttk.Label(
            network_frame,
            text="Interface:"
        ).grid(row=2, column=0, sticky="w")

        ttk.Label(
            network_frame,
            textvariable=self.interface_var
        ).grid(row=2, column=1, sticky="w")
        
        # Search Bar
        search_frame = ttk.Frame(self, padding=(12, 6))
        search_frame.pack(fill="x")

        ttk.Label(search_frame, text="Search SSID:").grid(row=0, column=0, padx=(0, 6))

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_frame, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.search_entry.bind("<KeyRelease>", self._filter_profiles)

        ttk.Button(search_frame, text="Clear", command=self._clear_search).grid(row=0, column=2, padx=(6, 0))
        search_frame.columnconfigure(1, weight=1)

        # Treeview
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=12, pady=8)

        self.tree = ttk.Treeview(
            box,
            columns=("ssid", "status"),
            show="headings",
            height=12
        )

        self.tree.heading(
            "ssid",
            text="Saved Wi‑Fi Networks",
            command=lambda: self._sort_tree("ssid", False)
        )

        self.tree.column(
            "ssid",
            width=500,
            stretch=True
        )

        self.tree.heading(
            "status",
            text="Status",
            command=lambda: self._sort_tree("status", False)
        )

        self.tree.column(
            "status",
            width=80,
            stretch=False
        )

        self.tree.pack(
            side="left",
            fill="both",
            expand=True
        )

        self.tree.bind(
            "<Double-1>",
            lambda e: self._show_password()
        )

        scrollbar = ttk.Scrollbar(
            box,
            orient="vertical",
            command=self.tree.yview
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        self.tree.configure(
            yscrollcommand=scrollbar.set
        )

        # Right-click context menu
        if SYSTEM == "Darwin":
            self.tree.bind(
                "<Button-2>",
                self._show_context_menu
            )

            self.tree.bind(
                "<Control-Button-1>",
                self._show_context_menu
            )
        else:
            self.tree.bind(
                "<Button-3>",
                self._show_context_menu
            )

        # Buttons
        btns = ttk.Frame(self, padding=10)
        btns.pack(fill="x")

        ttk.Button(btns, text="Show Password", command=self._show_password).pack(side="left")
        ttk.Button(btns, text="Refresh", command=self._load_profiles_async).pack(side="left", padx=6)

        self.copy_btn = ttk.Button(btns, text="Copy Password", command=self._copy_password, state="disabled")
        self.copy_btn.pack(side="left", padx=6)

        ttk.Button(btns, text="Help", command=self._show_help).pack(side="right")

        # Status
        self.status = tk.StringVar(value="Loading Wi‑Fi profiles…")
        ttk.Label(self, textvariable=self.status, padding=8).pack(fill="x")

        # ============================================================
        #  Inline Password Display Panel (Option B)
        # ============================================================
        panel = ttk.LabelFrame(self, text="Password Details", padding=12)
        panel.pack(fill="x", padx=12, pady=10)

        ttk.Label(panel, text="SSID:", font=("Helvetica", 12, "bold")).grid(row=0, column=0, sticky="w")
        self.ssid_label = ttk.Label(panel, text="—", font=("Helvetica", 12))
        self.ssid_label.grid(row=0, column=1, sticky="w")

        ttk.Label(panel, text="Password:", font=("Helvetica", 12, "bold")).grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.password_label = ttk.Label(panel, text="—", font=("Helvetica", 12))
        self.password_label.grid(row=1, column=1, sticky="w", pady=(6, 0))

        # Show/Hide + Copy buttons
        self.toggle_btn = ttk.Button(panel, text="Show", command=self._toggle_password, state="disabled")
        self.toggle_btn.grid(row=1, column=2, padx=6)

        ttk.Button(panel, text="Copy SSID", command=self._copy_ssid).grid(row=0, column=2, padx=6)
        ttk.Button(panel, text="Copy Password", command=self._copy_password).grid(row=1, column=3, padx=6)

        panel.columnconfigure(1, weight=1)
        
    def _clear_password(self):
        self.last_password = None
        self.password_label.config(text="—")

    def _clear_clipboard(self):

        self.clipboard_clear()

        self.clipboard_timer = None

        self.status.set(
            "Clipboard cleared automatically."
        )

    # ============================================================
    #  Keyboard Shortcuts
    # ============================================================
    def _bind_shortcuts(self):
        self.bind_all("<Command-f>", lambda e: self._focus_search())
        self.bind_all("<Control-f>", lambda e: self._focus_search())

    def _focus_search(self):
        self.search_entry.focus()
        self.search_entry.select_range(0, "end")

    # ============================================================
    #  Profile Loading (Async)
    # ============================================================
    def _load_profiles_async(self):
        self.status.set("Scanning for Wi‑Fi profiles…")
        self._clear_inline_panel()
        threading.Thread(target=self._load_profiles, daemon=True).start()

    def _load_profiles(self):
        try:
            profiles = sorted(self.manager.list_profiles(), key=str.lower)
            self.after(0, lambda: self._update_profile_list(profiles))
        except Exception as e:
            self.after(0, lambda: self.status.set(f"Error: {e}"))

    def _update_profile_list(self, profiles):

        self.all_profiles = profiles

        self.sort_column = None
        self.sort_reverse = False

        for item in self.tree.get_children():
            self.tree.delete(item)

        for profile in profiles:

            Status="Saved"

            self.tree.insert(
                "",
                "end",
                values=(profile,"Saved")
            )

        if profiles:
            self.status.set(
                f"Found {len(profiles)} Wi‑Fi profile(s)."
            )
        else:
            self.status.set(
                "No Wi‑Fi profiles found."
            )

        if self.sort_column:
            self._sort_tree(
                self.sort_column,
                self.sort_reverse
            )

    # ============================================================
    #  Search / Filter
    # ============================================================
    def _filter_profiles(self, event=None):

        query = self.search_var.get().lower()

        for item in self.tree.get_children():
            self.tree.delete(item)

        for profile in self.all_profiles:

            if query in profile.lower():

                self.tree.insert(
                    "",
                    "end",
                    values=(profile, "Saved")
                )

    def _sort_tree(self, column, reverse):

        self.sort_column = column
        self.sort_reverse = reverse

        data = [
            (
                self.tree.set(item, column),
                item
            )
            for item in self.tree.get_children("")
        ]

        data.sort(
            reverse=reverse,
            key=lambda x: x[0].lower()
        )

        for index, (_, item) in enumerate(data):
            self.tree.move(
                item,
                "",
                index
            )

        self.tree.heading(
            column,
            command=lambda:
            self._sort_tree(
                column,
                not reverse
            )
        )

        self.sort_reverse = reverse

    def _clear_search(self):
        self.search_var.set("")
        self._filter_profiles()

    # ============================================================
    #  Inline Panel Helpers
    # ============================================================
    def _clear_inline_panel(self):
        self.ssid_label.config(text="—")
        self.password_label.config(text="—")
        self.toggle_btn.config(state="disabled")
        self.copy_btn.config(state="disabled")
        self.password_visible = False
        self.last_password = None
        self.current_ssid = None

    def _update_inline_panel(self, ssid, password):
        self.current_ssid = ssid
        self.last_password = password

        self.ssid_label.config(text=ssid)
        self.password_label.config(text="*" * len(password))
        self.toggle_btn.config(state="normal")
        self.copy_btn.config(state="normal")
        self.password_visible = False
        self.after(60000, self._clear_password)

    def _toggle_password(self):
        if not self.last_password:
            return

        if self.password_visible:
            self.password_label.config(text="*" * len(self.last_password))
            self.toggle_btn.config(text="Show")
        else:
            self.password_label.config(text=self.last_password)
            self.toggle_btn.config(text="Hide")

        self.password_visible = not self.password_visible

    # ============================================================
    #  Password Handling
    # ============================================================
    def _show_password(self):
        selected = self.tree.selection()

        if not selected:

            messagebox.showinfo(
                "No Selection",
                "Please select a Wi‑Fi profile."
            )

            return

        ssid = self.tree.item(
            selected[0],
            "values"
        )[0]

        try:
            pw = self.manager.get_password(ssid)
            if pw:
                self._update_inline_panel(ssid, pw)
                self.status.set(f"Password retrieved for {ssid}.")
            else:
                self.status.set("Password not found or requires elevated privileges.")
        except Exception as e:
            messagebox.showerror("Error", str(e))
            self.status.set("Error retrieving password.")

    def _copy_password(self):

        selected = self.tree.selection()

        if not selected:
            return

        ssid = self.tree.item(
            selected[0],
            "values"
        )[0]

        try:

            password = self.manager.get_password(ssid)

            if password:
                self.clipboard_clear()
                self.clipboard_append(password)

                self.status.set(
                    f"Password copied for {ssid}"
                    )

                if self.clipboard_timer:
                    self.after_cancel(
                        self.clipboard_timer
                    )

                self.clipboard_timer = self.after(
                    30000,
                    self._clear_clipboard
                )


        except Exception as e:

            messagebox.showerror(
                "Error",
                str(e)
            )

    def _copy_ssid(self):

        selected = self.tree.selection()

        if not selected:
            return

        ssid = self.tree.item(
            selected[0],
            "values"
        )[0]

        self.clipboard_clear()
        self.clipboard_append(ssid)

        self.after(
            30000,
            self._clear_clipboard
        )

        self.status.set(
            f"Copied SSID: {ssid}"
        )

    def _quit_app(self):
        self.destroy()


    # ============================================================
    #  Context Menu
    # ============================================================
    def _show_context_menu(self, event):

        item = self.tree.identify_row(event.y)

        if item:
            self.tree.selection_set(item)

        menu = tk.Menu(self, tearoff=0)

        menu.add_command(
            label="Copy SSID",
            command=self._copy_ssid
        )

        menu.add_command(
            label="Copy Password",
            command=self._copy_password
        )

        menu.tk_popup(
            event.x_root,
            event.y_root
        )

    # ============================================================
    #  Help
    # ============================================================
    def _show_help(self):
        messagebox.showinfo(
            "Help",
            (
                "Notes:\n"
                "- Windows: Run as Administrator if netsh fails.\n"
                "- macOS: Allow Keychain access.\n"
                "- Linux: Requires nmcli.\n"
                "Use responsibly."
            )
        )

    def _show_about(self):
        messagebox.showinfo(
            "About Wi‑Fi Password Viewer",
            "Wi‑Fi Password Viewer\nVersion 1.0\n\nCreated by Stuart Jack (c) 2026.\nPowered by Python + Tkinter."
        )

# ============================================================
#  Run App
# ============================================================
if __name__ == "__main__":
    WifiPasswordViewer().mainloop()
