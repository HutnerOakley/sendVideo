# SendVideo 内置模型许可与版权声明

本文件列出 SendVideo 随附的两个模型。分发包含这些模型的源码或便携包时，请保留本声明、同目录中的许可全文和模型随附的说明。各项许可适用于相应的第三方材料，不为 SendVideo 自有代码授予许可。

## Vosk 中文语音识别模型

- 项目与版本为 Vosk（Alpha Cephei）发布的 `vosk-model-small-cn-0.22`。
- 随附目录为 `models/vosk-model-small-cn-0.22/`，用于本地普通话识别。
- [官方模型列表](https://alphacephei.com/vosk/models)将该模型列为 Apache-2.0。随附 [Apache License 2.0 全文](Apache-2.0.txt)，[许可原文来源](https://www.apache.org/licenses/LICENSE-2.0.txt)。
- [官方模型压缩包](https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip)内的 14 个文件均原样保留，包括 README。该压缩包未附单独的版权声明或 NOTICE 文件。
- 官方 ZIP 的 SHA-256 为 `3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba`。

## Mosaic 神经风格迁移模型

- 随附文件为 `models/mosaic-9.onnx`，用于离线神经绘画，文件内容与上游一致。
- [ONNX Model Zoo 的 Fast Neural Style 模型说明](https://github.com/onnx/models/blob/main/validated/vision/style_transfer/fast_neural_style/README.md)将 Mosaic 模型标为 BSD-3-Clause，并列出贡献者 Jennifer Wang。
- 原始模型来自 [PyTorch Examples 的 Fast Neural Style 项目](https://github.com/pytorch/examples/tree/main/fast_neural_style)。下列版权声明及随附的 [BSD 3-Clause 许可全文](BSD-3-Clause.txt)来自[该项目的 LICENSE](https://github.com/pytorch/examples/blob/main/LICENSE)，包含许可条件与免责声明。

> Copyright (c) 2017, Pytorch contributors  
> All rights reserved.

- [ONNX 模型文件](https://github.com/onnx/models/blob/main/validated/vision/style_transfer/fast_neural_style/model/mosaic-9.onnx)的 SHA-256 为 `fa646dedade881243f8d5a2ceb7de2b93675b21fc24f7482894ac4851a9a0a47`。

## 其他组件

其他运行依赖和服务见[依赖与来源](../依赖与来源.txt)。用户自行配置的 Ollama、ComfyUI 权重和远程服务各自适用其提供方的条款。
