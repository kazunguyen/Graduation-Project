import json
import re

file_path = "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Reveal_grace_enhanced/optimize_prompt_dspy.ipynb"
with open(file_path, "r", encoding="utf-8") as f:
    nb = json.load(f)

for cell in nb["cells"]:
    if cell["cell_type"] == "code" and "class VertexGenerativeLM" in "".join(cell["source"]):
        # We will just rewrite the whole cell source from scratch based on the expected content
        # Because replacing string by string is brittle.
        
        # Let's extract the exact cell content and modify line by line
        lines = "".join(cell["source"]).splitlines()
        
        new_lines = []
        has_threading = False
        
        for line in lines:
            if "import threading" in line:
                has_threading = True
        
        if not has_threading:
            new_lines.append("import threading")
        
        skip = False
        i = 0
        while i < len(lines):
            line = lines[i]
            
            # Replace self.model with self.vertex_model
            line = line.replace("self.model = GenerativeModel", "self.vertex_model = GenerativeModel")
            line = line.replace("self.model.generate_content", "self.vertex_model.generate_content")
            
            # Remove incorrectly placed locks
            if "self.cache_lock = threading.Lock()" in line:
                i += 1
                continue
                
            new_lines.append(line)
            
            # Add cache_lock initialization after unsaved_calls = 0 in __init__
            if "self.unsaved_calls = 0" in line and "def __init__" in "".join(lines[:i]):
                # Make sure it's in __init__ by checking indentation or just add it
                # We'll just add it where it belongs. Actually, there are two unsaved_calls = 0
                # One in __init__, one in __call__.
                # The one in __init__ is at indentation 8 spaces (or similar)
                pass
            
            i += 1

        # Re-construct carefully
        final_lines = []
        in_call = False
        
        i = 0
        while i < len(new_lines):
            line = new_lines[i]
            
            if "def __call__" in line:
                in_call = True
                
            if "self.unsaved_calls = 0" in line and not in_call:
                final_lines.append(line)
                indent = line[:len(line) - len(line.lstrip())]
                final_lines.append(indent + "self.cache_lock = threading.Lock()")
            elif "# Lưu vào dict bộ nhớ" in line and in_call:
                final_lines.append(line)
                # Next few lines are the cache updating logic.
                # Let's wrap them in with self.cache_lock:
                indent = line[:len(line) - len(line.lstrip())]
                final_lines.append(indent + "with self.cache_lock:")
                
                # Consume lines until self.unsaved_calls = 0
                i += 1
                while i < len(new_lines):
                    inner_line = new_lines[i]
                    if inner_line.strip() == "":
                        final_lines.append(inner_line)
                    else:
                        inner_indent = inner_line[:len(inner_line) - len(inner_line.lstrip())]
                        final_lines.append(inner_indent + "    " + inner_line.lstrip())
                    
                    if "self.unsaved_calls = 0" in inner_line:
                        break
                    i += 1
            else:
                final_lines.append(line)
            i += 1
            
        cell["source"] = [line + "\n" for line in final_lines]
        
        # Remove trailing newline from the last line
        if cell["source"] and cell["source"][-1].endswith("\n"):
            cell["source"][-1] = cell["source"][-1][:-1]

with open(file_path, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=1)
