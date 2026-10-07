Mục đích là để chạy lại [Grace-with-filters](../GRACE-with-filters) khi đã chốt contract chung [evaluation_contract.yaml](../STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml).

Bước đầu tiên là chốt các đầu vào dùng chung trong [[CONTRACT]](./[CONTRACT]/README.md): snapshot dataset, schema canonical, prompt, parser và schema response. Không run nào được tự tải lại dataset theo `@main`; phải dùng snapshot local và kiểm tra `datasets/dataset_manifest.json`.
