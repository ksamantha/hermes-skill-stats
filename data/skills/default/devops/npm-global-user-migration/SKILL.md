---
name: npm-global-user-migration
description: Migrate sudo-installed npm global packages to user-level (~/.npm-global) — fix broken permissions, update systemd, restore service.
triggers:
  - User mentions "sudo npm install -g" causing problems
  - npm EACCES errors on global install/update
  - npm prefix points to /usr and node_modules owned by root
  - Need to migrate a globally-installed CLI tool (e.g. openclaw) to user space
---

# Migrate sudo npm global packages to user-level

## Detection — confirm the problem

```bash
npm config get prefix       # returns /usr → BAD
ls -la /usr/lib/node_modules/  # owned by root → BAD
npm root -g                     # /usr/lib/node_modules → BAD
touch $(npm root -g)/.test     # Permission denied → confirmed
```

## Step 1: Backup before touching anything

```bash
BACKUP_DIR="$HOME/npm-migration-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_DIR"
npm ls -g --depth=0 --json > "$BACKUP_DIR/packages.json"

# Back up config dirs (not node_modules — those get reinstalled)
cp ~/.config/systemd/user/*.service "$BACKUP_DIR/" 2>/dev/null
cp ~/.<toolname>/config.yaml "$BACKUP_DIR/" 2>/dev/null
cp ~/.<toolname>/*.env "$BACKUP_DIR/" 2>/dev/null
cp /etc/systemd/system/*.service "$BACKUP_DIR/" 2>/dev/null  # root-owned services
```

## Step 2: Stop all services

```bash
systemctl --user stop <service>.service
sudo systemctl stop <service>.service  # if root-level exists
# Verify: ps aux | grep <toolname>
```

## Step 3: Fix npm prefix

```bash
mkdir -p ~/.npm-global
npm config set prefix ~/.npm-global

# Add to .bashrc and .profile
echo 'export PATH="$HOME/.npm-global/bin:$PATH"' >> ~/.bashrc
echo 'export PATH="$HOME/.npm-global/bin:$PATH"' >> ~/.profile
export PATH="$HOME/.npm-global/bin:$PATH"
```

## Step 4: Remove old sudo packages

```bash
# For each package installed with sudo:
sudo npm uninstall -g <package>
# Verify symlink is gone: ls -la /usr/bin/<package>
```

## Step 5: Reinstall as user

```bash
npm install -g <package>@<version>   # match original version

# Verify:
which <package>           # should be ~/.npm-global/bin/<package>
ls -la $(npm root -g)     # owned by user, not root
```

## Step 6: Update systemd services

Service files at `~/.config/systemd/user/<service>.service` likely reference `/usr/lib/node_modules/`. Update `ExecStart` paths:

```bash
# Old:  ExecStart=/usr/bin/node /usr/lib/node_modules/<pkg>/dist/index.js ...
# New:  ExecStart=/usr/bin/node /home/<user>/.npm-global/lib/node_modules/<pkg>/dist/index.js ...
```

Then reload:

```bash
systemctl --user daemon-reload
```

## Step 7: Clean up root-level systemd duplicates

```bash
sudo systemctl disable <service>.service
sudo rm /etc/systemd/system/<service>.service
sudo systemctl daemon-reload
```

## Step 8: Start and verify

```bash
systemctl --user start <service>.service
systemctl --user is-active <service>.service

# Run doctor/health check if available
<package> doctor --fix  2>&1
<package> status         2>&1
```

## Step 9: Final checks

```bash
npm ls -g --depth=0                                       # all user-owned
find ~/.npm-global -not -user $USER | head                # should be empty
ps aux | grep <toolname> | grep -v grep                    # running as $USER
systemctl --user list-units --type=service | grep <toolname>
```

## Step 2.5: Kill residual root processes

After stopping services, some tools have orphaned updater/standalone child processes running as root. Clean these before uninstalling:

```bash
# Find and kill root-owned residual processes
sudo pkill -f "<toolname>.*updater" 2>/dev/null
sudo pkill -f "<toolname>.*standalone" 2>/dev/null

# Verify: ps aux | grep -E "<toolname>" | grep -v grep
```

## Pitfalls

- **Do not delete `~/.config/<tool>` or `~/.<tool>`** — these are user-owned config, not the problem. The problem is only `/usr/lib/node_modules/`.
- **Bundled plugin deps** — some tools install runtime deps to the old prefix location. Run the tool's equivalent of `doctor --fix` after migration to install them to the new prefix. **Note:** `doctor --fix` may automatically restart the gateway service, causing a brief outage. Wait for the service to come back up before verifying.
- **Companion npm packages** — some tools have ecosystem packages installed alongside them (e.g. `clawhub`, `acpx`, `@tencent-weixin/openclaw-weixin`, `defuddle`). These were also installed with sudo and must be migrated too. List all root-owned packages first: `ls /usr/lib/node_modules/`.
- **Mission Control / companion services** — may have separate working-directory issues (e.g. `status=200/CHDIR` meaning the WorkingDirectory path doesn't exist). Check logs with `journalctl --user -u <service> -n 10`. If broken and unwanted, stop + disable + delete the service file.
- **WSL**: Windows host npm installs (under `/mnt/c/Users/.../AppData/Roaming/npm/`) are separate from WSL Linux npm. The `which` command may find the Windows version if PATH order is wrong — ensure `~/.npm-global/bin` is first.
- **System-level services** (root user) often use different config files than user-level services. If a service has both, disable the root one and keep only the user one.
- **Stale `/opt/<tool>` directories** — some tools install root-owned data to `/opt/<tool>/`. After removing the root-level service, clean up: `sudo rm -rf /opt/<tool>`.
