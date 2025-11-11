#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import subprocess
import webbrowser
from pathlib import Path
from datetime import datetime

def run(cmd, cwd=None, check=True):
    proc = subprocess.run(
        cmd, cwd=cwd, shell=isinstance(cmd, str),
        text=True, capture_output=True
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {cmd}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

def bin_exists(name):
    try:
        run([name, "--version"])
        return True
    except Exception:
        return False

def ask(prompt, default=None):
    sfx = f" [{default}]" if default else ""
    val = input(f"{prompt}{sfx}: ").strip()
    return val if val else default

def ask_yes_no(prompt, default=True):
    sfx = "O/n" if default else "o/N"
    while True:
        r = input(f"{prompt} [{sfx}] ").strip().lower()
        if r == "" and default is not None:
            return default
        if r in ("o","oui","y","yes"): return True
        if r in ("n","non","no"): return False
        print("Répondre par o/oui ou n/non.")

GITIGNORE_MIN = """# Basique
*.log
.DS_Store
.env
# Python
__pycache__/
*.pyc
.venv/
# Node
node_modules/
dist/
# IDE
.vscode/
.idea/
"""

def main():
    print("=== Upload GitHub (git + gh) — sans API HTTP ===")

    if not bin_exists("git"):
        print("❌ git n'est pas installé ou introuvable dans le PATH.")
        sys.exit(1)

    folder = ask("Chemin du dossier à uploader", ".")
    repo_input = ask("Nom du dépôt GitHub (owner/nom-repo ou juste nom)")
    if not repo_input:
        print("❌ Nom de dépôt requis."); sys.exit(1)

    branch = ask("Branche", "main")
    default_msg = f"chore: auto upload {datetime.now().isoformat(timespec='seconds')}"
    commit_msg = ask("Message de commit", default_msg)

    create_repo = ask_yes_no("Créer le dépôt via la CLI 'gh' s'il n'existe pas ?", True)
    private_repo = False
    if create_repo:
        if not bin_exists("gh"):
            print("❌ La CLI GitHub 'gh' est requise pour créer le dépôt. Installe-la ou réponds 'non'.")
            sys.exit(1)
        if run("gh auth status", check=False)[0] != 0:
            print("❌ Pas connecté à GitHub via 'gh'. Lance 'gh auth login' puis réessaie.")
            sys.exit(1)
        private_repo = ask_yes_no("Créer le dépôt en privé ?", True)

    protocol = ask("Protocole du remote (ssh/https)", "ssh").lower()
    if protocol not in ("ssh", "https"):
        print("❌ Protocole invalide (ssh ou https)."); sys.exit(1)

    open_in_browser = ask_yes_no("Ouvrir le dépôt dans le navigateur après le push ?", True)

    project_path = Path(folder).resolve()
    if not project_path.is_dir():
        print(f"❌ Dossier introuvable: {project_path}"); sys.exit(1)

    if "/" in repo_input:
        owner, name = repo_input.split("/", 1)
        full_repo = f"{owner}/{name}"
    else:
        owner, name = None, repo_input
        full_repo = name  # 'gh' déduira l'owner connecté

    # Init git + branche locale
    if not (project_path / ".git").exists():
        print("→ Initialisation du dépôt git…")
        run(["git", "init"], cwd=project_path)
    run(["git", "checkout", "-B", branch], cwd=project_path, check=False)

    # .gitignore minimal
    gi = project_path / ".gitignore"
    if not gi.exists():
        gi.write_text(GITIGNORE_MIN, encoding="utf-8")
        print("→ .gitignore créé.")

    # Config locale user si absente
    code, out, _ = run("git config user.name", cwd=project_path, check=False)
    if code != 0 or not out:
        run(["git", "config", "user.name", "auto-uploader"], cwd=project_path)
    code, out, _ = run("git config user.email", cwd=project_path, check=False)
    if code != 0 or not out:
        run(["git", "config", "user.email", "auto@local"], cwd=project_path)

    # Stage + commit si changements
    run(["git", "add", "-A"], cwd=project_path)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(project_path)).returncode != 0:
        run(["git", "commit", "-m", commit_msg], cwd=project_path)
        print("→ Commit effectué.")
    else:
        print("ℹ️  Aucun changement à committer.")

    def remote_url(owner, name, protocol):
        if protocol == "ssh":
            return f"git@github.com:{owner}/{name}.git"
        return f"https://github.com/{owner}/{name}.git"

    # Création/vérification du repo via gh (⚠️ sans --branch)
    if create_repo:
        print("→ Vérification/Création du dépôt via gh…")
        exists = (run(f"gh repo view {full_repo}", check=False)[0] == 0)
        visibility_flag = "--private" if private_repo else "--public"
        if not exists:
            print(f"→ Création {full_repo} ({'privé' if private_repo else 'public'})…")
            # NOTE: suppression de --branch (non supporté)
            run([
                "gh","repo","create", full_repo, visibility_flag,
                "--source", str(project_path), "--remote","origin",
                "--push"  # pousse la branche actuellement checkoutée
            ], cwd=project_path)
            print("✅ Dépôt créé et premier push effectué.")
        else:
            # S'assurer que 'origin' existe
            code, out, _ = run(["git","remote","get-url","origin"], cwd=project_path, check=False)
            if code != 0:
                if owner:
                    url = remote_url(owner, name, protocol)
                else:
                    # récupère l’URL via gh
                    if protocol == "ssh":
                        url = run(["gh","repo","view", full_repo, "--json","sshUrl","--jq",".sshUrl"], cwd=project_path)[1]
                    else:
                        base = run(["gh","repo","view", full_repo, "--json","url","--jq",".url"], cwd=project_path)[1]
                        url = base + ".git"
                run(["git","remote","add","origin", url], cwd=project_path)
                print(f"→ Remote 'origin' ajouté: {url}")
    else:
        code, out, _ = run(["git","remote","get-url","origin"], cwd=project_path, check=False)
        if code != 0:
            if not owner:
                print("⚠️  Fournis owner/nom-repo pour configurer le remote automatiquement.")
                sys.exit(1)
            url = remote_url(owner, name, protocol)
            run(["git","remote","add","origin", url], cwd=project_path)
            print(f"→ Remote 'origin' ajouté: {url}")

    # Suivi + push (toujours fait explicitement)
    run(["git","fetch","origin"], cwd=project_path, check=False)
    run(["git","push","-u","origin", branch], cwd=project_path, check=False)

    # Ouvrir dans le navigateur
    if open_in_browser:
        try:
            if bin_exists("gh"):
                run(["gh","repo","view", f"{owner + '/' if owner else ''}{name}", "--web"])
            else:
                url = f"https://github.com/{owner+'/'+name if owner else name}"
                webbrowser.open(url)
            print("🌐 Dépôt ouvert dans le navigateur.")
        except Exception as e:
            print(f"⚠️ Impossible d’ouvrir le navigateur: {e}")

    print(f"✅ Upload terminé sur {owner + '/' if owner else ''}{name} ({branch}).")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrompu."); sys.exit(130)
    except Exception as e:
        print(f"\n❌ Erreur: {e}"); sys.exit(1)
