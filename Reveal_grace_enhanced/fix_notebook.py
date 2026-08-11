import json

file_path = "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Reveal_grace_enhanced/optimize_prompt_dspy.ipynb"
with open(file_path, "r", encoding="utf-8") as f:
    nb = json.load(f)

for cell in nb["cells"]:
    if cell["cell_type"] == "code" and "class VertexGenerativeLM" in "".join(cell["source"]):
        source = "".join(cell["source"])
        
        # Replace self.model with self.vertex_model
        source = source.replace("self.model = GenerativeModel", "self.vertex_model = GenerativeModel")
        source = source.replace("self.model.generate_content", "self.vertex_model.generate_content")
        
        # Add threading import if needed
        if "import threading" not in source:
            source = "import threading\n" + source
            
        # Add cache_lock initialization
        if "self.cache_lock =" not in source:
            source = source.replace("self.unsaved_calls = 0", "self.unsaved_calls = 0\n        self.cache_lock = threading.Lock()")
        
        # Wrap the caching logic with lock
        if "with self.cache_lock:" not in source:
            old_logic = "        # Lưu vào dict bộ nhớ\n" \
                        "        self.cache_dict[cache_key] = response.text\n" \
                        "        self.unsaved_calls += 1\n" \
                        "\n" \
                        "        # Lưu xuống .pkl sau mỗi CACHE_SAVE_INTERVAL calls\n" \
                        "        if self.unsaved_calls >= CACHE_SAVE_INTERVAL:\n" \
                        "            with open(CACHE_FILE, \"wb\") as f:\n" \
                        "                pickle.dump(self.cache_dict, f)\n" \
                        "            self.unsaved_calls = 0"
            
            new_logic = "        # Lưu vào dict bộ nhớ\n" \
                        "        with self.cache_lock:\n" \
                        "            self.cache_dict[cache_key] = response.text\n" \
                        "            self.unsaved_calls += 1\n" \
                        "\n" \
                        "            # Lưu xuống .pkl sau mỗi CACHE_SAVE_INTERVAL calls\n" \
                        "            if self.unsaved_calls >= CACHE_SAVE_INTERVAL:\n" \
                        "                with open(CACHE_FILE, \"wb\") as f:\n" \
                        "                    pickle.dump(self.cache_dict, f)\n" \
                        "                self.unsaved_calls = 0"
            
            source = source.replace(old_logic, new_logic)
        
        # Split lines keeping the \n at the end of each line
        new_source = []
        for line in source.splitlines(True):
            new_source.append(line)
        cell["source"] = new_source
        
        print("Updated the cell!")

with open(file_path, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=1)
