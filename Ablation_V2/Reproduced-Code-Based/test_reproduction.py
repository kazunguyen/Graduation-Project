"""Focused integrity tests: no API calls, no benchmark predictions."""
from pathlib import Path
from types import SimpleNamespace
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from reproduction_pipeline import Config,Pipeline,ROOT,digest,exclusive_stage,fingerprint,fit_contracted_prompt,load_module,local_paper_hash,original_source_dir,parse_graphml,raw_graph_context,read_graph_feature,read_response_checkpoint,sequence_similarity,write_graph_feature,write_jsonl
from run_readiness import load_vertex_environment

resource_wait=load_module(ROOT/"Graduation-Project/Ablation_V2/notebook_resource_wait.py","test_notebook_resource_wait")


GRAPH = '''<graphml xmlns="http://graphml.graphdrawing.org/xmlns">
<key id="kind" for="node" attr.name="labelV" attr.type="string"/>
<key id="order" for="node" attr.name="ORDER" attr.type="int"/>
<key id="edge" for="edge" attr.name="labelE" attr.type="string"/>
<graph edgedefault="directed">
<node id="root"><data key="kind">METHOD</data></node>
<node id="second"><data key="kind">RETURN</data><data key="order">2</data></node>
<node id="first"><data key="kind">PARAM</data><data key="order">1</data></node>
<edge source="root" target="second"><data key="edge">AST</data></edge>
<edge source="root" target="first"><data key="edge">AST</data></edge>
</graph></graphml>'''
TMP=Path(__file__).resolve().parent/"tmp_checks"
TMP.mkdir(exist_ok=True)


class IntegrityTests(unittest.TestCase):
    def test_workspace_project_replaces_stale_kernel_environment(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            project_env=root/"Graduation-Project"/".env"
            project_env.parent.mkdir()
            project_env.write_text("VERTEX_PROJECT=quang-dung-main-project\n",encoding="utf-8")
            with patch.dict("os.environ",{"VERTEX_PROJECT":"grace-enhanced"}):
                load_vertex_environment(root)
                self.assertEqual(os.environ["VERTEX_PROJECT"],"quang-dung-main-project")

    def test_paper_hash_is_optional_metadata(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            with patch("reproduction_pipeline.original_source_dir",return_value=None):
                self.assertIsNone(local_paper_hash(root))
            source=root/"GRACE-original-code"
            source.mkdir()
            (source/"paper.pdf").write_bytes(b"paper")
            self.assertEqual(local_paper_hash(root),digest(b"paper"))

    def test_original_source_can_be_configured_after_relocation(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            source=Path(directory)/"relocated"
            source.mkdir()
            with patch.dict("os.environ",{"GRACE_ORIGINAL_CODE_DIR":str(source)}):
                self.assertEqual(original_source_dir(ROOT),source.resolve())

    def test_memory_wait_recovers_a_wrapped_allocation_error(self):
        attempts=[]
        def work():
            attempts.append(1)
            if len(attempts)==1:
                raise RuntimeError("Cannot allocate memory")
            return "ready"
        with patch.object(resource_wait.time,"sleep",return_value=None):
            self.assertEqual(resource_wait.retry_memory(work,"test"),"ready")
        self.assertEqual(len(attempts),2)

    def test_ablation_stage_can_lock_the_shared_reproduction_cache(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            stage=SimpleNamespace(cache=root/"derived",lock_cache=root/"shared",cfg=SimpleNamespace(dataset="devign"))
            @exclusive_stage
            def guarded(value):
                return value.lock_cache/".pipeline.lock"
            lock=guarded(stage)
            self.assertTrue(lock.is_file())
            self.assertFalse(stage.cache.exists())

    def test_v3_outputs_are_isolated_for_both_profiles_and_datasets(self):
        for variant in ("code", "paper"):
            for dataset in ("devign", "reveal"):
                pipeline=Pipeline(Config(variant=variant,dataset=dataset,split="test",root=ROOT))
                self.assertEqual(pipeline.output.name,"test_v3")
                self.assertEqual(pipeline.contract["prompt_context_policy"]["context_limit"],24000)

    def test_compressed_graph_cache_detects_changed_content(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            path=Path(directory)/"features.json.gz"
            feature={"code_sha256":digest("code"),"nodes":[{"id":"1","type":"METHOD"}],"edges":[]}
            feature["feature_sha256"]=fingerprint(feature)
            write_graph_feature(path,feature)
            self.assertEqual(read_graph_feature(path),feature)
            feature["nodes"][0]["type"]="CHANGED"
            write_graph_feature(path,feature)
            with self.assertRaises(ValueError): read_graph_feature(path)

    def test_checkpoint_recovers_only_unfinished_last_record(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            path=Path(directory)/"checkpoint.jsonl"
            rows=[{"record_id":"1","raw_response":"0"}]
            write_jsonl(path,rows)
            with path.open("ab") as handle: handle.write(b'{"record_id":')
            self.assertEqual(read_response_checkpoint(path),rows)
            with path.open("ab") as handle: handle.write(b'broken\n')
            with self.assertRaises(ValueError): read_response_checkpoint(path)

    def test_simsbt_is_preorder_with_child_order_not_graphml_order(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            p=Path(directory)/"graph.xml"
            p.write_text(GRAPH)
            graph=parse_graphml(p)
            self.assertEqual(graph["simsbt"],["METHOD","PARAM","RETURN"])

    def test_no_untyped_graph_claim(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            p=Path(directory)/"empty.xml"
            p.write_text('<graphml xmlns="http://graphml.graphdrawing.org/xmlns"><graph/></graphml>')
            with self.assertRaises(ValueError):
                parse_graphml(p)

    def test_raw_graph_caps_keep_edges_referentially_valid(self):
        graph={"nodes":[{"id":str(i),"type":"CALL","code":"f()"} for i in range(100)],"edges":[{"src":str(i),"dst":str(i+1),"label":"CFG"} for i in range(99)]}
        text,meta=raw_graph_context(graph,{"graph_nodes_max":25,"graph_edges_max":25})
        self.assertEqual(meta["nodes"],25)
        self.assertEqual(meta["edges"],24)
        self.assertNotIn("24 -> 25",text)
        self.assertNotIn("SLICE",text)

    def test_paper_levenshtein_differs_from_source_seqratio(self):
        self.assertEqual(sequence_similarity(["A"],["B"],1),0.5)
        self.assertEqual(sequence_similarity(["A"],["B"],2),0.0)

    def test_test_subset_is_rejected(self):
        with self.assertRaises(ValueError):
            Config(split="test",max_targets=2).validate()

    def test_unicode_context_respects_byte_bound_and_prefix(self):
        base=load_module(ROOT/"Graduation-Project/Ablation_V2/Devign/Ablations/Full-cai-tien/full_cai_tien_pipeline.py","test_prompt_base")
        template=(ROOT/"Graduation-Project/Ablation_V2/Devign/Contract/prompt_template.txt").read_text(encoding="utf-8")
        policy={"target_code_max_chars":3000,"standard_demo_max_chars":1500,"context_limit":24000}
        demos=[{"label":i % 2,"code":"字"*1500} for i in range(4)]
        prompt,meta=fit_contracted_prompt(base,template,"字"*3000,"",demos,"Classify this C/C++ function.",policy)
        self.assertLessEqual(len(prompt.encode("utf-8")),24000)
        self.assertLessEqual(meta["target_chars_used"],3000)
        self.assertTrue(any(n < 1500 for n in meta["demo_chars_used"]))
        self.assertEqual(meta["prompt_utf8_bytes"],len(prompt.encode("utf-8")))
        self.assertFalse(meta["token_count_measured"])

    def test_semantic_profiles_only_rerank_common_candidates(self):
        import numpy as np
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            target={"record_id":"q","code_sha256":digest("q")}
            train=[{"record_id":str(i)} for i in range(60)]
            initial=[str(i) for i in range(50)]
            candidates=[{**target,"initial_candidate_ids":initial}]
            vectors=np.random.default_rng(42).normal(size=(61,8)).astype("float32")
            for variant in ("code","paper"):
                pipe=self.fake_pipe(root,variant)
                results=pipe.semantic_candidates(vectors,[target],train,candidates)
                self.assertEqual(len(results[0]["semantic_candidates"]),5)
                self.assertTrue({c["record_id"] for c in results[0]["semantic_candidates"]}.issubset(initial))

    def fake_pipe(self,root,variant):
        pipe=object.__new__(Pipeline)
        pipe.cfg=Config(variant=variant,dataset="devign",split="validation")
        pipe.output=root/variant
        pipe.cache=root/"cache"
        pipe.contract_path=root/"contract.yaml"
        pipe.contract_path.write_text("fixed contract")
        pipe.paths={"output":root/"full"}
        def features(text):
            return {"tokens":set(text.split()),"calls":set(),"guards":set()}
        def jaccard(a,b):
            return len(a&b)/len(a|b) if a|b else 0
        pipe.base=SimpleNamespace(features=features,jaccard=jaccard)
        return pipe

    def test_shared_pool_retains_full_train_and_excludes_target_code(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            target={"record_id":"devign:validation:q","code":"same code","code_sha256":digest("same code")}
            train=[{"record_id":f"devign:train:{i}","code":f"code {i}","code_sha256":digest(f"code {i}")} for i in range(70)]
            train.append({"record_id":"devign:train:copy","code":"same code","code_sha256":target["code_sha256"]})
            code=self.fake_pipe(root,"code").candidates([target],train)
            paper=self.fake_pipe(root,"paper").candidates([target],train)
            self.assertEqual(code,paper)
            self.assertEqual(len(code[0]["initial_candidate_ids"]),50)
            self.assertNotIn(target["code_sha256"],code[0]["candidate_code_sha256"])

    def test_poisoned_cached_pool_cannot_introduce_query(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            root=Path(directory)
            pipe=self.fake_pipe(root,"code")
            target={"record_id":"devign:validation:q","code":"query","code_sha256":digest("query")}
            train=[{"record_id":f"devign:train:{i}","code":str(i),"code_sha256":digest(str(i))} for i in range(50)]
            train[0]["code_sha256"]=target["code_sha256"]
            write_jsonl(pipe.paths["output"]/"retrieval"/"retrievals.jsonl",[{**target,"initial_candidate_ids":[r["record_id"] for r in train]}])
            with self.assertRaises(ValueError):
                pipe.candidates([target],train)

    def test_notebook_code_cells_compile(self):
        base=Path(__file__).resolve().parent.parent
        for folder in ("Reproduced-Code-Based","Reproduced-Paper-Based"):
            for notebook in ((base/folder/"full-pipeline.ipynb"), (base/folder/"devign"/"full-pipeline.ipynb"), (base/folder/"reveal"/"full-pipeline.ipynb")):
                data=json.loads(notebook.read_text(encoding="utf-8"))
                self.assertEqual(data["nbformat"],4)
                code="\n".join("".join(cell["source"]) for cell in data["cells"] if cell["cell_type"]=="code")
                self.assertIn('pipeline.output.name.endswith("_v3")',code)
                for cell in data["cells"]:
                    if cell["cell_type"]=="code":
                        compile("".join(cell["source"]),str(notebook),"exec")


if __name__=="__main__":
    unittest.main()
