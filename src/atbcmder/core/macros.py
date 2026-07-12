import os

def expand_macros(template: str, active_panel_path: str, target_panel_path: str, selected_file_name: str) -> str:
    """Expands macros in an external command string."""
    res = template
    res = res.replace("%p", active_panel_path)
    res = res.replace("%t", target_panel_path)
    res = res.replace("%f", selected_file_name)
    d_path = os.path.join(active_panel_path, selected_file_name) if selected_file_name else active_panel_path
    res = res.replace("%d", d_path)
    return res
