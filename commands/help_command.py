"""
help_command.py — Structured Discord Blockquote-Embed Help Manifest
"""

COMMANDS_DOC = {
    "core": {
        "title": "CORE & CONFIG",
        "description": "Text utilities, prefix, echo, channel & token setup",
        "commands": {
            "help": ("Show command overview, category submenu, or usage.", ".help [category | command]"),
            "prefix": ("Change or inspect the active command prefix.", ".prefix [new_prefix]"),
            "say": ("Echo a custom message into the current channel.", ".say <text>"),
            "custom": ("Start custom spammer message with optional count limit.", ".custom <msg> [count|off]"),
            "set": ("Configure target channel ID, HF token, or prefix.", ".set cid [channel_id | all]"),
            "hftoken": ("Set or inspect the masked Hugging Face token.", ".hftoken [hf_token]"),
            "cid": ("Display the current channel ID.", ".cid"),
            "uid": ("Get your user ID or a mentioned user's ID.", ".uid [@user]"),
            "addl": ("Add a Discord UID to authorized listeners.", ".addl <uid | @user>"),
            "dashboard": ("Show or set the live Render / web dashboard link.", ".dashboard [url]"),
            "ping": ("Check node connection and active vision engine.", ".ping"),
            "status": ("View status or recent caught/missed/added names.", ".status [history last <count>]"),
            "history": ("View paginated catch history.", ".history [page]"),
            "allow": ("Add a channel ID to active listening targets.", ".allow [channel_id]"),
            "block": ("Remove a channel ID from listening targets.", ".block [channel_id]"),
            "purge": ("Delete recent messages sent by the account.", ".purge [count | all]"),
        },
    },
    "autocatcher": {
        "title": "AUTOCATCHER",
        "description": "AI Poketwo catching & failsafe controls",
        "commands": {
            "dark": ("Toggle Poketwo autocatcher ON/OFF.", ".dark"),
            "cooldown": ("Display catch cooldown & protection status.", ".cooldown"),
            "stop": ("Emergency halt the autocatcher.", ".stop"),
        },
    },
    "prompts": {
        "title": "PROMPTS",
        "description": "Confirm or cancel Poketwo action buttons",
        "commands": {
            "yes / accept": ("Confirm active Poketwo prompt.", ".yes OR .accept"),
            "no / disagree": ("Cancel active Poketwo prompt.", ".no OR .disagree"),
        },
    },
}

COMMAND_SUGGESTIONS = {
    "catch": "dark",
    "autocatch": "dark",
    "on": "dark",
    "off": "dark",
    "start": "dark",
    "cmds": "help",
    "menu": "help",
    "helpp": "help",
    "info": "status",
    "hist": "history",
    "catches": "history",
    "clear": "purge",
    "del": "purge",
    "delete": "purge",
    "purgeall": "purge",
    "channel": "cid",
    "user": "uid",
    "echo": "say",
    "prefixx": "prefix",
    "token": "hftoken",
    "hf": "hftoken",
    "dasbaord": "dashboard",
    "dash": "dashboard",
    "url": "dashboard",
    "link": "dashboard",
    "render": "dashboard",
    "addlistener": "addl",
    "listener": "addl",
    "addlisten": "addl",
}


def _blockquote(lines):
    """Formats a list of lines as a Discord Markdown blockquote embed."""
    return "\n".join(f"> {line}" if line else ">" for line in lines)


def get_help_manifest(prefix, query=None):
    """
    Generates structured Discord blockquote-embed help text (and fallback card lines).
    """
    prefix = prefix or "."
    query = query.strip().lower() if query else ""

    # Case 1: Category Submenu requested (e.g. .help core or .help autocatcher)
    if query in COMMANDS_DOC:
        cat_data = COMMANDS_DOC[query]
        lines = [
            f"[ {cat_data['title']} ]",
            f"Description: {cat_data['description']}",
        ]
        embed_lines = [
            f"### **DARK ZEUS — {cat_data['title']}**",
            f"*{cat_data['description']}*",
            "",
        ]
        for cmd_name, (desc, usage) in cat_data["commands"].items():
            usage_fmt = usage.replace(".", prefix, 1) if usage.startswith(".") else usage
            lines.append(f"{prefix}{cmd_name.split()[0]} : {desc} ({usage_fmt})")
            embed_lines.append(f"**`{usage_fmt}`** — {desc}")

        embed_lines.extend(["", f"-# Type `{prefix}help` for main menu • `{prefix}help <command>` for details"])
        return lines, f"Help - {cat_data['title']}", _blockquote(embed_lines)

    # Case 2: Specific Command requested (e.g. .help set or .help hftoken)
    if query:
        for _, cat_data in COMMANDS_DOC.items():
            for cmd_name, (desc, usage) in cat_data["commands"].items():
                aliases = [a.strip() for a in cmd_name.split("/")]
                if query in aliases or query == cmd_name:
                    usage_fmt = usage.replace(".", prefix, 1) if usage.startswith(".") else usage
                    lines = [
                        f"[ COMMAND: {prefix}{query.upper()} ]",
                        f"Category: {cat_data['title']}",
                        f"Description: {desc}",
                        f"Usage: {usage_fmt}",
                    ]
                    embed_lines = [
                        f"### **COMMAND: `{prefix}{query}`**",
                        f"**Category:** {cat_data['title']}",
                        f"**Description:** {desc}",
                        f"**Usage:** `{usage_fmt}`",
                    ]
                    return lines, f"Help - {query}", _blockquote(embed_lines)

        suggestion = COMMAND_SUGGESTIONS.get(query)
        if suggestion:
            lines = [f"Unknown command: {prefix}{query}", f"Did you mean: {prefix}{suggestion}?"]
            embed_lines = [
                f"**Unknown Command:** `{prefix}{query}`",
                f"Did you mean **`{prefix}{suggestion}`**?",
                f"-# Type `{prefix}help` for all commands.",
            ]
            return lines, "Help Suggestion", _blockquote(embed_lines)

        lines = [f"Unknown help topic: {query}", f"Type {prefix}help for all commands."]
        embed_lines = [
            f"**Not Found:** `{query}`",
            f"-# Type `{prefix}help` to open the command menu.",
        ]
        return lines, "Help Error", _blockquote(embed_lines)

    # Case 3: Main Embedded Help Menu
    lines = [
        "[ DARK ZEUS - COMMAND SYSTEM ]",
        f"Active Prefix: {prefix}",
    ]
    embed_lines = [
        "### **DARK ZEUS**",
        f"**Prefix:** `{prefix}`  •  **Categories:** `core`, `autocatcher`, `prompts`",
        "",
        "**Core & Configuration**",
        f"`{prefix}help [topic]` • `{prefix}prefix [char]` • `{prefix}say <text>` • `{prefix}custom <msg> [count]`",
        f"`{prefix}set cid [id|all]` • `{prefix}hftoken [token]` • `{prefix}addl <uid>` • `{prefix}dashboard`",
        f"`{prefix}cid` • `{prefix}uid [@user]` • `{prefix}allow [id]` • `{prefix}block [id]` • `{prefix}ping` • `{prefix}status` • `{prefix}history [page]` • `{prefix}purge [n|all]`",
        "",
        "**Autocatcher & Prompts**",
        f"`{prefix}dark` *(toggle ON/OFF)* • `{prefix}cooldown` • `{prefix}stop` • `{prefix}yes` / `{prefix}no`",
        "",
        f"-# Tip: Run `{prefix}help core` or `{prefix}help <command>` for detailed usage.",
    ]
    for cat_key, cat_data in COMMANDS_DOC.items():
        lines.append(f"- {cat_data['title']} ({prefix}help {cat_key}): {cat_data['description']}")

    return lines, "System Command Guide", _blockquote(embed_lines)


def handle_unknown_command(cmd_name, prefix):
    """Guides the user when an unrecognized command is typed."""
    prefix = prefix or "."
    suggestion = COMMAND_SUGGESTIONS.get(cmd_name.lower())
    if suggestion:
        lines = [f"Unknown command: {prefix}{cmd_name}", f"Did you mean: {prefix}{suggestion}?"]
        embed_lines = [
            f"**Unknown Command:** `{prefix}{cmd_name}`",
            f"Did you mean **`{prefix}{suggestion}`**?",
            f"-# Type `{prefix}help` for all commands.",
        ]
    else:
        lines = [f"Unknown command: {prefix}{cmd_name}", f"Type {prefix}help for command list."]
        embed_lines = [
            f"**Unknown Command:** `{prefix}{cmd_name}`",
            f"-# Type `{prefix}help` to view all commands.",
        ]
    return lines, "Command Guide", _blockquote(embed_lines)
