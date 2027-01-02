# 出典の一覧

この頁で分かること: 方法の台帳が引く、規格・手引き・記事の題と版と URL。

- 方法の手順は、規格と公的な手引きに依る
- 実務の記事は、現場の数・失敗・工夫として引く。1 社・1 人の実例である
- 原文はリポジトリに置かない。取り直すときは、URL と取得日で取る

| 項目 | 内容 |
|---|---|
| 対象 | [方法の台帳](./methods.md)が引く出典の全部 |
| 読む人 | 決まりの根拠の原文を読みたい人、汎用版を直す担当 |
| 関連 | どの方法に当てたかは[方法の台帳](./methods.md) |

この頁は `payload/tools/methods.py sync` が、`payload/templates/standards/methods.yaml` の `sources:` から作る（手で直さない）。

## 規格・公的な手引き・方法の原典

「原本か転載か」: 原本 = 発行元が公開している版。著者の頁 = 著者が自分で置いた版。第三者の転載 = 発行元でない所の写し、またはほかの文書が引いた値（原本と照らすまで、その値を既定にしない）。

| ID | 題 | 版 | 発行元 | URL | 取得日 | 原本か転載か | 種別 | 引いている方法 | 取れなかった理由・注記 |
|---|---|---|---|---|---|---|---|---|---|
| SRC-J1 | DS-100 デジタル・ガバメント推進標準ガイドライン | 2026-06-12 | デジタル社会推進会議（デジタル庁） | <https://www.digital.go.jp/resources/standard_guidelines> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-MG-02・MT-MG-03・MT-MG-04・MT-OP-01・MT-OP-02・MT-OP-04・MT-OP-06・MT-PM-05・MT-PM-07・MT-PM-08・MT-PM-14・MT-PM-15・MT-PM-18 | 一覧の頁から PDF。PDF の URL は控えていない |
| SRC-J2 | DS-120 デジタル・ガバメント推進標準ガイドライン実践ガイドブック | 2026-06-12（PDF の表紙。URL のファイル名は 20260715） | デジタル庁 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/0af5ce68/20260715_resources_standard_guidelines_guideline_05.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-01・MT-CI-03・MT-CI-06・MT-DS-01・MT-DS-02・MT-DS-03・MT-DS-04・MT-DS-05・MT-DS-06・MT-DS-08・MT-DS-10・MT-MG-01・MT-MG-02・MT-MG-03・MT-MG-04・MT-MG-05・MT-OP-01・MT-OP-02・MT-OP-03・MT-OP-04・MT-OP-05・MT-OP-06・MT-OP-07・MT-OP-08・MT-OP-09・MT-PM-01・MT-PM-02・MT-PM-03・MT-PM-05・MT-PM-06・MT-PM-08・MT-PM-10・MT-PM-12・MT-PM-14・MT-PM-18・MT-PM-30・MT-RQ-03・MT-RV-03・MT-TS-01・MT-TS-02・MT-TS-03・MT-TS-04・MT-TS-06・MT-TS-07・MT-TS-08・MT-TS-09・MT-TS-10・MT-TS-11・MT-TS-12・MT-TS-13 | — |
| SRC-J4 | 工程レビュー実施手順書（1.3 版）・別紙 実施フロー・チェックシート①〜③・工程レビュー結果シート | 2023-03-31 | デジタル庁 | <https://www.digital.go.jp/resources/standard_guidelines> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-01・MT-KZ-03・MT-PM-02・MT-PM-09・MT-RQ-01・MT-RQ-02・MT-RV-01・MT-RV-04・MT-RV-07・MT-RV-08 | 上の一覧の頁の「工程レビュー実施手順書一式」の ZIP |
| SRC-J5 | DS-200 政府情報システムにおけるセキュリティ・バイ・デザインガイドライン | 第二版 2024-01-31 | デジタル庁 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/7e3e30b9/20240131_resources_standard_guidelines_guidelines_01.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-01・MT-SC-02・MT-SC-04・MT-SC-05・MT-SC-06・MT-SC-08 | — |
| SRC-J6 | DS-201 政府情報システムにおけるセキュリティリスク分析ガイドライン | 2023-03-31 | デジタル庁 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/1b65a1dc/20230411_resources_standard_guidelines_guideline_01.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-01・MT-SC-03・MT-SC-07 | — |
| SRC-J7 | DS-221 政府情報システムにおける脆弱性診断導入ガイドライン | 2024-02-06 | デジタル庁 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/7fefc9ee/20240206_resources_standard_guidelines_guidelines_01.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-08 | — |
| SRC-J8 | DS-930 AI駆動開発実践ガイドブック | 1.0 2026-12-17 | デジタル庁 戦略・組織グループ | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/d6556305/20261217_resources_standard_guidelines_guideline_01.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-IM-01・MT-IM-02・MT-IM-05・MT-SC-02 | — |
| SRC-J9 | DS-670.1 ユーザビリティガイドライン | 2026-06-12 | デジタル社会推進会議幹事会 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/a0942cf4/20260612_usability_guidelines.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-UI-01・MT-UI-02・MT-UI-04・MT-UI-05 | — |
| SRC-J10 | DS-672.1 ウェブアクセシビリティ広報向けガイドブック | 2026-06-01 | デジタル庁 | <https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/e2a06143-ed29-4f1d-9c31-0f06fca67afc/6090aefa/20260601_web_accessibility_guide_for_public_relations.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-WR-03・MT-WR-05 | — |
| SRC-J11 | デジタル庁デザインシステム β版 | v2.18.5（入口の頁の表示） | デジタル庁 | <https://design.digital.go.jp/dads/> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-UI-03 | — |
| SRC-J12 | 共通フレーム 2013 第 3 部（共通フレームとガイダンス） | 2013 | IPA SEC | <https://www.ipa.go.jp/publish/secbooks20130304.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-01・MT-MG-05・MT-OP-02・MT-PM-06・MT-PM-08・MT-PM-14・MT-PM-30・MT-RV-06 | — |
| SRC-J13 | ユーザのための要件定義ガイド 第 2 版（2 刷） | 2019-12 | IPA | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000wrt-att/000079352.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-RQ-01・MT-RQ-03 | — |
| SRC-J14 | 非機能要求グレード（紹介の頁） | — | IPA | <https://www.ipa.go.jp/archive/digital/iot-en-ci/jyouryuu/hikinou/ent03-b.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-MG-01・MT-RQ-02 | — |
| SRC-J15 | 機能要件の合意形成ガイド ver.1.0 概要編 | 2010 | IPA SEC | <https://www.ipa.go.jp/archive/digital/iot-en-ci/jyouryuu/ent03-a.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-09・MT-RQ-04・MT-RQ-05・MT-RQ-06・MT-RV-06・MT-UI-02・MT-UI-03 | 000004517.pdf |
| SRC-J16 | 機能要件の合意形成ガイド ver.1.0 画面編 | 2010 | IPA SEC | <https://www.ipa.go.jp/archive/files/000004521.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-09・MT-UI-02・MT-UI-03 | — |
| SRC-J17 | 機能要件の合意形成ガイド ver.1.0 バッチ編 | 2010 | IPA SEC | — | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-09 | URL を控えていない。URL は控えていない（J15 の入口の頁から |
| SRC-J19 | IT プロジェクトの「見える化」下流工程編 | 2006 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000xha-att/000005111.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-RQ-06・MT-TS-05・MT-TS-09 | 案内 secbooks20060619 |
| SRC-J20 | IT プロジェクトの「見える化」 上流工程編 | 2007 | IPA SEC | <https://www.ipa.go.jp/archive/publish/secbooks20070501.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-PM-07・MT-RQ-06・MT-RV-02 | — |
| SRC-J21 | IT プロジェクトの「見える化」 中流工程編 | 2008-08 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000ylb-att/000005134.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-11 | 案内 secbooks20081006 |
| SRC-J22 | IT プロジェクトの「見える化」 総集編 | 2008 | IPA SEC | <https://www.ipa.go.jp/archive/publish/secbooks20081020.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-04・MT-PM-07・MT-RV-02 | — |
| SRC-J23 | 定量的品質予測のススメ | 2008 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000yw8-att/000005133.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-TS-05・MT-TS-09・MT-TS-10 | 案内 secbooks20081117 |
| SRC-J24 | 続 定量的品質予測のススメ | 2011-03 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000zi2-att/000005143.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-RV-02・MT-RV-03・MT-RV-04・MT-TS-09 | 案内 secbooks20110315 |
| SRC-J25 | ソフトウェア開発データ白書 2018-2019 | 2018 | IPA 社会基盤センター | <https://www.ipa.go.jp/archive/publish/wp-sd/qv6pgp0000000vv2-att/000069381.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-PM-01・MT-PM-04・MT-PM-09・MT-PM-16 | 案内 wp-sd/sd2018.html |
| SRC-J26 | ソフトウェア開発データが語るメッセージ 2015 | 2015-09 | IPA SEC | <https://www.ipa.go.jp/archive/files/000047951.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-TS-05 | — |
| SRC-J27 | 高信頼化ソフトウェアのための開発手法ガイドブック | 2011-03 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp0000000zlp-att/000005144.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-04・MT-DS-11・MT-IM-02・MT-IM-04 | — |
| SRC-J28 | プロセス改善ナビゲーションガイド 自律改善編 | 2013-03 | IPA SEC | <https://www.ipa.go.jp/archive/publish/secbooks20130315.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-05 | 000027628.pdf |
| SRC-J30 | システム再構築を成功に導くユーザガイド 第 2 版 | 2018 | IPA SEC | <https://www.ipa.go.jp/archive/publish/qv6pgp000000117x-att/000057294.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-MG-04・MT-MG-06・MT-MG-07・MT-MG-08・MT-MG-09・MT-MG-10・MT-MG-11・MT-TS-02 | 案内 secbooks20180223 |
| SRC-J32 | 情報システム・モデル取引・契約書（第二版） | 2025-04-08 更新（Word） | IPA | <https://www.ipa.go.jp/digital/model/model20201222.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-PM-06・MT-PM-11・MT-PM-12・MT-PM-13・MT-PM-15・MT-RV-06 | — |
| SRC-J33 | 安全なウェブサイトの作り方 改訂第 7 版 | 2021-03 | IPA | <https://www.ipa.go.jp/security/vuln/websecurity/ug65p900000196e2-att/000017316.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-IM-03 | 案内 websecurity/about.html |
| SRC-J34 | セキュリティ・バイ・デザイン導入指南書 | 2022-08。本書に「有効期限は、発行日から２年間」とあり、今は期限切れ | IPA 産業サイバーセキュリティセンター 中核人材育成プログラム 5 期生の「システム開発のセキュリティ向上」プロジェクト | — | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-03 | URL を控えていない。URL は控えていない。本書に「有効期限は、発行日から２年間」とある。発行の日は 2022-08 で日は未確認のため、期限は 2024-08-01 とした |
| SRC-J35 | 公用文作成の考え方（建議）と解説 | 2022-01-07 | 文化審議会 | <https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93651301_01.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-WR-01・MT-WR-02・MT-WR-03・MT-WR-04 | — |
| SRC-J36 | JUAS「ソフトウェアメトリックス調査」の工数・工期の式 | 未確認 | 日本情報システム・ユーザー協会 | — | 2026-12-24 | 第三者の転載 | 公的な手引き・方法の原典 | MT-PM-02・MT-PM-09 | 原本を取っていない（工程レビューのチェックシート②が引いた式だけ）。取っていない。転載の元: SRC-J4 |
| SRC-G1 | Schedule Assessment Guide（GAO-16-89G） | 2015-12 | 米国 GAO | <https://www.gao.gov/assets/gao-16-89g.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-PM-01 | — |
| SRC-G2 | Cost Estimating and Assessment Guide（GAO-20-195G） | 2020-03 | 米国 GAO | <https://www.gao.gov/assets/gao-20-195g.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-PM-02・MT-PM-03 | — |
| SRC-G3 | IEEE/ISO/IEC 29148-2018（要約） | 2018 | IEEE SA | <https://standards.ieee.org/ieee/29148/6937/> | 2026-12-24 | 原本 | 規格 | MT-RQ-04 | — |
| SRC-G4 | IEEE 1028-2008（要約） | 2008 | IEEE SA | <https://standards.ieee.org/ieee/1028/4402/> | 2026-12-24 | 原本 | 規格 | MT-RV-01 | — |
| SRC-G5 | EARS Official Guide | 未確認 | Alistair Mavin | <https://alistairmavin.com/ears/> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-RQ-05 | — |
| SRC-G6 | MoSCoW Prioritisation | 未確認 | Agile Business Consortium（DSDM） | <https://www.agilebusiness.org/dsdm-project-framework/moscow-prioritisation.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-RQ-03 | 転送先 resource/what-is-moscow-prioritization/ |
| SRC-G7 | ODC（Orthogonal Defect Classification）の紹介と Concept Paper | 未確認 | Chillarege Inc | <https://www.chillarege.com/docs/Papers/concept> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-RV-05 | — |
| SRC-G8 | The C4 model（Diagrams・Container・Review checklist） | 未確認 | Simon Brown | <https://c4model.com/diagrams> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-DS-01 | 、/diagrams/container 、/diagrams/checklist |
| SRC-G9 | Documenting Architecture Decisions | 2011-11-15 | Michael Nygard（Cognitect の blog） | <https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-DS-02 | — |
| SRC-G10 | arc42 Documentation | 未確認 | arc42 | <https://docs.arc42.org/> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-03 | 取得したのはこの入口の下の home の頁 |
| SRC-G11 | ATAM: Method for Architecture Evaluation（CMU/SEI-2000-TR-004） | 2000-08 | CMU SEI | <https://insights.sei.cmu.edu/documents/629/2000_005_001_13706.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-04 | — |
| SRC-G12 | FIPS PUB 184 Integration Definition for Information Modeling（IDEF1X） | 1993 | NIST | <https://nvlpubs.nist.gov/nistpubs/Legacy/FIPS/fipspub184.pdf> | 2026-12-24 | 原本 | 規格 | MT-DS-05 | — |
| SRC-G13 | OpenAPI Specification v3.1.0 | 3.1.0 | OpenAPI Initiative | <https://spec.openapis.org/oas/v3.1.0.html> | 2026-12-24 | 原本 | 規格 | MT-DS-06 | — |
| SRC-G14 | RFC 9457 Problem Details for HTTP APIs | 2023-07 | IETF | <https://www.rfc-editor.org/rfc/rfc9457.txt> | 2026-12-24 | 原本 | 規格 | MT-DS-07 | — |
| SRC-G15 | RFC 9110 HTTP Semantics | 2022-06 | IETF | <https://www.rfc-editor.org/rfc/rfc9110.txt> | 2026-12-24 | 原本 | 規格 | MT-DS-08 | — |
| SRC-G16 | PEP 8 – Style Guide for Python Code | 未確認 | Python | <https://peps.python.org/pep-0008/> | 2026-12-24 | 原本 | 規格 | MT-IM-01 | — |
| SRC-G17 | Google Engineering Practices（What to look for・The Standard of Code Review） | 未確認 | Google | <https://google.github.io/eng-practices/review/reviewer/looking-for.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-IM-02 | 、/standard.html |
| SRC-G18 | OWASP ASVS 5.0.0 | 2025-05 | OWASP | <https://raw.githubusercontent.com/OWASP/ASVS/v5.0.0/5.0/OWASP_Application_Security_Verification_Standard_5.0.0_en.pdf> | 2026-12-24 | 原本 | 規格 | MT-SC-01 | — |
| SRC-G19 | OWASP Top 10:2025（2021 も） | 2025 | OWASP | <https://owasp.org/Top10/2025/> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-02 | — |
| SRC-G20 | Threats - Microsoft Threat Modeling Tool（STRIDE） | 未確認 | Microsoft Learn | <https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-03 | — |
| SRC-G21 | AWS Well-Architected Framework の Security・Reliability の柱 | 未確認 | AWS | <https://docs.aws.amazon.com/wellarchitected/latest/framework/security.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-04 | 、/reliability.html |
| SRC-G22 | The NIST Cybersecurity Framework 2.0（CSWP 29） | 2024-02 | NIST | <https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-SC-05 | — |
| SRC-G23 | 10 Usability Heuristics for User Interface Design | 1994・2020 更新 | Nielsen Norman Group | <https://www.nngroup.com/articles/ten-usability-heuristics/> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-UI-01 | — |
| SRC-G24 | WCAG 2.2 | W3C 勧告 2024-12-12 | W3C | <https://www.w3.org/TR/WCAG22/> | 2026-12-24 | 原本 | 規格 | MT-UI-02・MT-WR-03 | — |
| SRC-G25 | テスト技術者資格制度 Foundation Level シラバス | 2023V4.0.J02（2023-04-12） | JSTQB（ISTQB CTFL v4.0 の日本語版） | <https://www.jstqb.jp/wordpress/wp-content/uploads/2026/02/CORE-FOUNDATION-FLシラバスCTFL.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-03・MT-CI-06・MT-PM-30・MT-RQ-07・MT-TS-01・MT-TS-02・MT-TS-03・MT-TS-04・MT-TS-05・MT-TS-06・MT-TS-07・MT-TS-08・MT-TS-15 | — |
| SRC-G27 | Site Reliability Engineering（3 章 Embracing Risk・4 章 SLO・5 章 Toil・15 章 Postmortem Culture） | 2016（Web 版） | Google | <https://sre.google/sre-book/embracing-risk/> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-02・MT-OP-03・MT-OP-05・MT-OP-07 | ほか 3 頁 |
| SRC-G28 | Continuous Integration | 2024-01 | Martin Fowler | <https://martinfowler.com/articles/continuousIntegration.html> | 2026-12-24 | 著者の頁 | 公的な手引き・方法の原典 | MT-CI-01・MT-CI-02・MT-CI-07 | — |
| SRC-G29 | DORA Capabilities: Continuous integration・Test automation | 未確認 | DORA（Google Cloud） | <https://dora.dev/capabilities/continuous-integration/> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-01・MT-CI-07 | — |
| SRC-G30 | Software Engineering at Google 11 章 Testing Overview（14 章 Larger Testing も） | 2020（Web 版） | Winters ほか（O'Reilly。著者が Web で公開） | <https://abseil.io/resources/swe-book/html/ch11.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-03・MT-CI-04 | — |
| SRC-G31 | pytest-xdist: Running tests across multiple CPUs | 未確認 | pytest-dev | <https://pytest-xdist.readthedocs.io/en/stable/distribution.html> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-05 | — |
| SRC-G32 | GitHub Docs（matrix・workflow syntax の paths・dependency caching） | 未確認 | GitHub | — | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-CI-05・MT-CI-06 | URL を控えていない。docs.github.com の 3 頁（URL は控えていない |
| SRC-G33 | The Scrum Guide | 2020-11 | Schwaber・Sutherland | <https://scrumguides.org/docs/scrumguide/v2020/2020-Scrum-Guide-US.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-KZ-03 | — |
| SRC-G34 | The Goal Question Metric Approach | 1994 | Basili・Caldiera・Rombach（Encyclopedia of Software Engineering, Wiley） | <https://www.cs.umd.edu/~mvz/handouts/gqm.pdf> | 2026-12-24 | 第三者の転載 | 公的な手引き・方法の原典 | MT-KZ-04 | 転載の元: 大学の講義資料の置き場にある写し。発行元の版ではない |
| SRC-G35 | Canon TDD | 2023-12-11 | Kent Beck | <https://newsletter.kentbeck.com/p/canon-tdd> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-IM-06 | — |
| SRC-G36 | テスト駆動開発の定義（Canon TDD の日本語訳と訳者の注） | 2024-03-08 | Kent Beck（日本語訳） | <https://t-wada.hatenablog.jp/entry/canon-tdd-by-kent-beck> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-IM-06 | — |
| SRC-G37 | Introducing BDD | 2006-09-20 | Dan North | <https://dannorth.net/blog/introducing-bdd/> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-TS-14 | — |
| SRC-G38 | Growing Object-Oriented Software, Guided by Tests（著者の頁の目次と図。二重の輪の図） | 2009（本）。頁の版は未確認 | Steve Freeman・Nat Pryce | <http://www.growing-object-oriented-software.com/> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-TS-14 | ほか 2 頁（目次・図。図は CC BY-SA 4.0） |
| SRC-G39 | Cucumber のドキュメント（Behaviour-Driven Development・Anti-patterns・Writing better Gherkin） | 未確認 | Cucumber | <https://cucumber.io/docs/bdd/> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-14 | ほか 2 頁 |
| SRC-G40 | pytest-bdd のドキュメント（Code generation helpers の節） | 9.0.1 | pytest-dev | <https://pytest-bdd.readthedocs.io/en/stable/> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-14 | — |
| SRC-G41 | Test Driven Development・Specification By Example（bliki） | 2023-12-11（Test Driven Development） | Martin Fowler | <https://martinfowler.com/bliki/TestDrivenDevelopment.html> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-IM-06 | ほか 1 頁（https://martinfowler.com/bliki/SpecificationByExample.html） |
| SRC-G42 | Claude Code Best Practices（Write tests, commit; code, iterate, commit の節） | 2025（写しは 2025-06-02） | Anthropic | <https://www.anthropic.com/engineering/claude-code-best-practices> | 2026-12-25 | 第三者の転載 | 公的な手引き・方法の原典 | MT-IM-06 | 転載の元: Internet Archive の 2025-06-02 の写し（今の URL は Claude Code の手引きに移り、この節が無い） |
| SRC-G50 | WireMock のドキュメント（Simulating Faults・Docker） | 3.13.3（Docker の版。文書の版は未確認） | WireMock | <https://wiremock.org/docs/simulating-faults/> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-16 | ほか 1 頁（https://wiremock.org/docs/standalone/docker/） |
| SRC-G51 | Prism の README と Dynamic Response Generation の手引き | 未確認 | Stoplight | <https://github.com/stoplightio/prism> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-16 | ほか 1 頁（docs/guides/01-mocking.md） |
| SRC-G52 | Pact のドキュメント（Introduction・What is Pact good for?） | 未確認 | Pact Foundation | <https://docs.pact.io/getting_started/what_is_pact_good_for> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-16 | ほか 1 頁（https://docs.pact.io/） |
| SRC-G53 | Toxiproxy の README | 2.10.0（Docker の版） | Shopify | <https://github.com/Shopify/toxiproxy> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-16 | — |
| SRC-G54 | atmoz/sftp の README | 未確認（版の名前が無く、Docker の digest で固定する） | atmoz | <https://github.com/atmoz/sftp> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-TS-16 | — |
| SRC-ISO9241-110 | ISO 9241-110:2020 Ergonomics of human-system interaction — Interaction principles | 2020 | ISO | — | 2026-12-24 | 原本 | 規格 | MT-UI-04 | ISO の頁がボットの確かめの頁しか返さない（2026-12-24） |
| SRC-G43 | A Case Study of Onboarding in Software Teams: Tasks and Strategies | 2021 | Ju・Sajnani・Kelly・Herzig（ICSE 2021） | <https://arxiv.org/pdf/2103.05055> | 2026-12-25 | 著者の頁 | 公的な手引き・方法の原典 | MT-PM-17 | 転載の元: arXiv の著者の版（学会の版は未確認） |
| SRC-G44 | Change impact analysis | 取得日の版（2026-12-25） | Wikipedia | <https://en.wikipedia.org/wiki/Change_impact_analysis> | 2026-12-25 | 第三者の転載 | 公的な手引き・方法の原典 | MT-RQ-07 | 転載の元: 二次の解説（Bohner と Arnold の区分の紹介。原典は未確認） |
| SRC-J40 | 情報システム・モデル取引・契約書〈アジャイル開発版〉（契約前チェックリストを含む） | 2020-03-31 | IPA | <https://www.ipa.go.jp/digital/model/agile20200331.html> | 2026-12-25 | 原本 | 公的な手引き・方法の原典 | MT-PM-26 | 契約書の PDF は案内の頁から（ug65p90000001ldr-att/000081484.pdf） |
| SRC-J37 | 機能要件の合意形成ガイド ver.1.0 システム振舞い編 | 2010 | IPA SEC | <https://www.ipa.go.jp/archive/files/000004525.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-12 | — |
| SRC-J38 | 機能要件の合意形成ガイド ver.1.0 データモデル編 | 2010 | IPA SEC | <https://www.ipa.go.jp/archive/files/000004509.pdf> | 2026-12-24 | 原本 | 公的な手引き・方法の原典 | MT-DS-12 | — |

## 実務の記事

「公開日」は記事の日付。「書き手」は会社の技術ブログなら会社名、個人の記事なら台帳の中の番号（本名・ハンドルは載せない。同じ番号は同じ書き手で、別々の書き手の数を数えるのに使う）。

| ID | 題 | 公開日 | 書き手 | 書き手の種別 | 載っている所 | URL | 取得日 | 引いている方法・慣習 |
|---|---|---|---|---|---|---|---|---|
| SRC-A-pm-01 | プロジェクトリーダーというお仕事 | 2020-03-08 | 個人-01 | 個人 | Qiita | <https://qiita.com/br_branch/items/bbbaba835b45e79efa5b> | 2026-12-24 | CU-06・MT-PM-01 |
| SRC-A-pm-02 | 炎上案件に突如ディレクターとして投入されたときにやってみたこと | 2015-04-23 | 個人-02 | 個人 | Qiita | <https://qiita.com/t_saeko/items/2b475b8657c826abc114> | 2026-12-24 | MT-PM-01 |
| SRC-A-pm-03 | ガントチャートはなぜプロジェクトで使えないのか | 2020-03-16 | 個人-03 | 個人 | はてブ経由（個人ブログ） | <https://mmth.pro/ja?p=1402> | 2026-12-24 | MT-PM-01 |
| SRC-A-pm-04 | 「ざっくり工数どのくらい？」に「ざっくり工数このくらい」で答えてはいけない | 2026-11-13 | 個人-04 | 個人 | Qiita | <https://qiita.com/tsutorm/items/c9ab1e1c64474c341d77> | 2026-12-24 | MT-PM-02 |
| SRC-A-pm-05 | 不安とストレスから解放される見積りとスケジュール方法 | 2016-09-09 | 個人-05 | 個人 | Qiita | <https://qiita.com/hirokidaichi/items/5a204a57a200569f755d> | 2026-12-24 | MT-PM-02 |
| SRC-A-pm-06 | エンジニアが知っておきたい工数見積もり術！ 無理ゲー進行から脱するために大切なコト | 2017-08-28 | 個人-06 | 個人 | はてブ経由（個人ブログ） | <https://en-ambi.com/itcontents/entry/2017/08/28/110000/> | 2026-12-24 | MT-PM-02 |
| SRC-A-pm-07 | 「順調です」は進捗報告じゃない。EVM実況とボールの回し方 | 2026-12-20 | 個人-07 | 個人 | Zenn | <https://zenn.dev/kuri_cmd/articles/evm-live-progress-reporting> | 2026-12-24 | CU-03・CU-08・MT-PM-03・MT-PM-09 |
| SRC-A-pm-08 | 組織全体でのEVMによるプロジェクト進捗管理(3/3) | 2023-11-08 | 個人-08 | 個人 | Qiita | <https://qiita.com/Masahiro_Kawasaki/items/9b670f6f9b62f847e959> | 2026-12-24 | CU-03・MT-PM-03 |
| SRC-A-pm-09 | なぜ、プロジェクトは予定どおりに進まないのか？―進捗管理で意識している5つのこと | 2024-12-25 | 個人-09 | 個人 | Qiita | <https://qiita.com/nakawodayo/items/c17828ca70a605723567> | 2026-12-24 | CU-02・CU-06・MT-PM-03 |
| SRC-A-pm-10 | 初中級プロマネはIPAデータ白書の統計情報を見積り、生産性、品質の観点で活用せよ | 2022-04-18 | 個人-10 | 個人 | はてブ経由（個人ブログ） | <https://forza.cocolog-nifty.com/blog/2022/04/post-3f3460.html> | 2026-12-24 | CU-04・MT-PM-04・MT-PM-16・MT-RV-03 |
| SRC-A-pm-11 | 「画面数×人月」はもう通じない？見積もり単位の変遷と、バイブコーディング時代の見積もり書 | 2026-11-07 | 個人-11 | 個人 | Qiita | <https://qiita.com/TH_stickey/items/f55fb76055988cf9d0ad> | 2026-12-24 | MT-PM-04 |
| SRC-A-pm-12 | プロジェクト計画書の作り方 | 2025-12-14 | 個人-12 | 個人 | Qiita | <https://qiita.com/atsushi_0000/items/9ca95002f7c9754d63bf> | 2026-12-24 | MT-PM-05 |
| SRC-A-pm-13 | PjMのルーティンとテンプレ | 2026-05-17 | レバテック開発部 | 会社の技術ブログ | Zenn | <https://zenn.dev/mconfjp/articles/pjm-rutine-and-template> | 2026-12-24 | CU-01・MT-PM-05 |
| SRC-A-pm-14 | 組織全体でのEVMによるプロジェクト進捗管理(1/3) | 2023-11-08 | 個人-08 | 個人 | Qiita | <https://qiita.com/Masahiro_Kawasaki/items/d52c985e13f6cc3ef33a> | 2026-12-24 | MT-PM-05 |
| SRC-A-pm-15 | 不確実性に立ち向かう一つのTips〜リスク管理に取り組んだ話〜 | 2022-06-07 | BASE株式会社 | 会社の技術ブログ | はてブ経由（BASEプロダクトチームブログ） | <https://devblog.thebase.in/entry/2022/06/07/131355> | 2026-12-24 | MT-PM-07 |
| SRC-A-pm-16 | わかりやすいリスクマネジメント～転ばぬ先の杖 | 2025-01-13 | 日本総合システム | 会社の技術ブログ | Qiita | <https://qiita.com/NSS_FS_ENG/items/5199aca2fb22d1b8d1d6> | 2026-12-24 | MT-PM-07 |
| SRC-A-pm-17 | なぜ、ウォーターフォールPMが書くリスク管理表ほど無駄なドキュメントは無いのか？ | 2026-12-19 | 個人-13 | 個人 | Zenn | <https://zenn.dev/pdfractal/articles/06a528fd4790c6> | 2026-12-24 | MT-PM-07 |
| SRC-A-pm-18 | 課題管理とは何か。私たちは何を課題とし、管理していくべきか。 | 2026-09-13 | 個人-14 | 個人 | Zenn | <https://zenn.dev/piguolabo/articles/3ddc26e6e91f47> | 2026-12-24 | MT-PM-08 |
| SRC-A-pm-19 | 課題管理表に入れるべき項目まとめ | 2025-09-04 | 個人-15 | 個人 | Zenn | <https://zenn.dev/platinadata/articles/16af8eeedb5544> | 2026-12-24 | CU-08・MT-PM-08 |
| SRC-A-pm-20 | 「リスク、課題、ToDo」の使い分けを今更ながら、あるいは課題のメタモルフォーゼ | 2015-06-24 | 個人-16 | 個人 | はてブ経由（ITmedia） | <https://blogs.itmedia.co.jp/magic/2015/06/todo.html> | 2026-12-24 | MT-PM-08 |
| SRC-A-pm-21 | WBSでは測れない上流工程の進捗 | 2026-07-24 | 個人-17 | 個人 | Zenn | <https://zenn.dev/id774/articles/753f3a9acd861d> | 2026-12-24 | MT-PM-09 |
| SRC-A-pm-22 | なぜリリース計画は遅延するの？「後ろめたくないバッファ」で解決する方法 | 2025-11-19 | ログラス | 会社の技術ブログ | Zenn | <https://zenn.dev/loglass/articles/7dfe1fb0aa1086> | 2026-12-24 | MT-PM-09 |
| SRC-A-pm-23 | 要件を知る人、決める人、契約する人——全部バラバラだったプロジェクトの末路：国民健康保険組合事件 | 2026-08-10 | 個人-18 | 個人 | はてブ経由（個人ブログ） | <https://dain.cocolog-nifty.com/myblog/2026/08/post-0261e8.html> | 2026-12-24 | MT-PM-10 |
| SRC-A-pm-24 | 要件が決まるまで、テコでも動きません！ | 2014-01-24 | 個人-19 | 個人 | はてブ経由（@IT） | <https://atmarkit.itmedia.co.jp/ait/articles/1401/24/news152.html> | 2026-12-24 | MT-PM-10・MT-PM-11 |
| SRC-A-pm-25 | 要件定義書のレビュー観点を、チェックリストにしてみた | 2026-11-24 | 個人-20 | 個人 | Zenn | <https://zenn.dev/vaonvn/articles/395e38023ae063> | 2026-12-24 | MT-PM-11・MT-RQ-01 |
| SRC-A-pm-26 | 見積・提案書に書いておくと不幸を減らせる前提条件 | 2022-07-31 | 個人-21 | 個人 | Zenn | <https://zenn.dev/nuits_jp/articles/2022-07-31-estimate-assumptions> | 2026-12-24 | MT-PM-11 |
| SRC-A-pm-27 | 納入したソフトの検収を速やかに終えてもらう方法：プロジェクトはなぜ失敗するのか（14） | 2009-01-06 | 個人-22 | 個人 | はてブ経由（@IT） | <https://atmarkit.itmedia.co.jp/ait/articles/0901/06/news144.html> | 2026-12-24 | MT-PM-12 |
| SRC-A-pm-28 | 「とりあえず触ってみてください」で受入テストを始めていませんか？要件定義で決める受入基準の書き方 | 2026-11-12 | 個人-11 | 個人 | Qiita | <https://qiita.com/TH_stickey/items/23d26568962034b72cf8> | 2026-12-24 | MT-PM-12 |
| SRC-A-pm-29 | システム開発に欠かせない契約の基礎知識まとめ | 2009-06-07 | 個人-23 | 個人 | はてブ経由（個人ブログ） | <https://gothedistance.hatenadiary.jp/entry/20090607/1244388792> | 2026-12-24 | MT-PM-12・MT-PM-15 |
| SRC-A-pm-30 | 野村vsIBM事件控訴審 東京高判令3.4.21（平31ネ1616） | 2021-06-20 | 個人-24 | 個人 | はてブ経由（個人ブログ） | <https://itlaw.hatenablog.com/entry/2021/06/20/020351> | 2026-12-24 | MT-PM-13 |
| SRC-A-pm-31 | 基本設計書は納品前ですが、システム作っちゃいました：IT訴訟 徹底解説（95） | 2022-03-07 | 個人-25 | 個人 | はてブ経由（@IT） | <https://atmarkit.itmedia.co.jp/ait/articles/2203/07/news010.html> | 2026-12-24 | MT-PM-13 |
| SRC-A-pm-32 | 【準委任契約ってマジ？】受託アジャイル開発をやって感じた"開発以外"について考える | 2026-04-20 | 有限会社テイク | 会社の技術ブログ | Zenn | <https://zenn.dev/bussystem_take/articles/2026-03-18-beyond-code-in-contract-agile> | 2026-12-24 | MT-PM-13 |
| SRC-A-pm-33 | 業務委託契約書を作成する時の弁護士からの５つのアドバイス | 未確認 | 個人-26 | 個人 | はてブ経由（個人ブログ） | <https://houmu-bu.com/outsourcing-agreement-370> | 2026-12-24 | MT-PM-15 |
| SRC-A-pm-34 | 開発生産性について議論する前に知っておきたいこと | 2022-12-22 | 個人-05 | 個人 | Qiita | <https://qiita.com/hirokidaichi/items/53f0865398829bdebef1> | 2026-12-24 | MT-PM-16 |
| SRC-A-pm-35 | ファンクションポイントって何？ざっくりだけど役立つ規模見積もり | 2025-09-28 | 個人-27 | 個人 | Zenn | <https://zenn.dev/hiruma_devlog/articles/4563ea75c85c7c> | 2026-12-24 | MT-PM-16 |
| SRC-A-pm-36 | 要件定義書の成果物を1枚ずつ解説する記事がなかったので、架空のプロジェクトで自分でつくって解説します | 2026-04-15 | 株式会社Digeon | 会社の技術ブログ | Zenn | <https://zenn.dev/digeon/articles/612cff3d96b3c0> | 2026-12-24 | MT-RQ-01 |
| SRC-A-pm-37 | 要件定義のレビュースキルの育成をはじめました | 2026-06-30 | TOKIUM | 会社の技術ブログ | Zenn | <https://zenn.dev/tokium_dev/articles/0825ac4ddd69fb> | 2026-12-24 | MT-RQ-01 |
| SRC-A-pm-38 | 自治体向けAIサービスに寄せられた約100件の要望をどう優先順位付けしたか | 2026-12-22 | GovTech東京 | 会社の技術ブログ | Zenn | <https://zenn.dev/govtechtokyo/articles/65fd7016821cd0> | 2026-12-24 | MT-RQ-03 |
| SRC-A-pm-39 | 「要件定義」のまえに、「要求定義」 | 2020-05-30 | 個人-28 | 個人 | note | <https://note.com/shoty/n/n821006286f0e> | 2026-12-24 | MT-RQ-03 |
| SRC-A-pm-40 | 納得感ある開発優先順位の付け方 | 2024-12-14 | 個人-29 | 個人 | Zenn | <https://zenn.dev/kaa_a_zu/articles/c087b8711ab934> | 2026-12-24 | MT-RQ-03 |
| SRC-A-pm-41 | 6チーム30分の定例会議で、僕らが本当に守りたいこと | 2026-02-25 | TOKIUM | 会社の技術ブログ | Zenn | <https://zenn.dev/tokium_dev/articles/8570a0c9f143da> | 2026-12-24 | CU-01 |
| SRC-A-pm-42 | 朝会で「キャパい」と言うようにしたら、進捗報告が要らなくなった | 2026-12-21 | kubell | 会社の技術ブログ | Zenn | <https://zenn.dev/kubell/articles/fce79b5d009d83> | 2026-12-24 | CU-01 |
| SRC-A-pm-43 | クライアントは進捗に興味がない。でも不安がっている。この不条理を解決する | 2022-09-22 | 個人-30 | 個人 | Zenn | <https://zenn.dev/ampersand/articles/3adb50015c24ee> | 2026-12-24 | CU-02 |
| SRC-A-pm-44 | 進捗報告リファクタリング | 2025-07-04 | ココナラ | 会社の技術ブログ | Zenn | <https://zenn.dev/coconala/articles/progress-report-refactoring> | 2026-12-24 | CU-02 |
| SRC-A-pm-45 | 設計レビューをどうはかるか | 2007-06-26 | 個人-31 | 個人 | はてブ経由（ITmedia） | <https://blogs.itmedia.co.jp/morisaki/2007/06/post_de05.html> | 2026-12-24 | CU-04 |
| SRC-A-pm-46 | 上流工程のバグは、下流工程で増幅する：プロジェクトはなぜ失敗するのか（13） | 2008-12-15 | 個人-22 | 個人 | はてブ経由（@IT） | <https://atmarkit.itmedia.co.jp/ait/articles/0812/15/news140.html> | 2026-12-24 | CU-04 |
| SRC-A-pm-47 | 【反省】初リードを務めたプロジェクトを3週間遅延させた話 | 2025-04-26 | ラッコ株式会社 | 会社の技術ブログ | Zenn | <https://zenn.dev/rakko_inc/articles/e5166ab3e0fb2c> | 2026-12-24 | CU-06 |
| SRC-A-pm-48 | エンジニアのための「ミーティング・メモ」入門 | 2021-12-03 | 個人-32 | 個人 | はてブ経由（個人ブログ） | <https://shinyorke.hatenablog.com/entry/meeting-memo> | 2026-12-24 | CU-07 |
| SRC-A-pm-49 | 議事録の書き方 基礎講座 | 2008-04-24 | ライブドア | 会社の技術ブログ | はてブ経由（ディレクターブログ） | <https://directorblog.jp/archives/50986750.html> | 2026-12-24 | CU-07 |
| SRC-A-pm-50 | コンサルティング会社完全サバイバルマニュアル（アナリスト編） | 2022-01-02 | 個人-33 | 個人 | note | <https://note.com/uudaiy/n/n2e934be9a200> | 2026-12-24 | CU-07 |
| SRC-A-pm-51 | 45の仕事力チェックリスト | 2023-07-25 | 才流 | 会社の技術ブログ | はてブ経由（才流 採用ブログ） | <https://sairu.co.jp/recruit/recruit-blog/8513/> | 2026-12-24 | CU-08 |
| SRC-A-pm-52 | Design Docs at Google | 2020-07-06 | 個人-87 | 個人 | 著者の頁（個人ブログ） | <https://www.industrialempathy.com/posts/design-docs-at-google/> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-53 | 中途入社のソフトウェアエンジニアがWebサービス開発に参加するとき役立ったこと | 2023-12-08 | 個人-88 | 個人 | はてブ経由（個人ブログ） | <https://kymmt.com/blog/posts/onboarding-2023> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-54 | オンボーディングをAIエージェントに任せたら、もはや別ゲーだった | 2026-10-07 | DeNA | 会社の技術ブログ | DeNA Engineering | <https://engineering.dena.com/blog/2026/10/ai-agent-onboarding/> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-55 | 配属直後、外付けの脳を作った話。Claude Code と作った個人ナレッジベースの中身 | 2026-08-21 | 個人-86 | 個人 | Zenn | <https://zenn.dev/b1rd0cean/articles/onboarding-external-brain-kb> | 2026-12-25 | MT-PM-17・MT-PM-18 |
| SRC-A-pm-56 | AIを使えばドキュメント整備はいらない？いやいや、今こそ人間が動くときだ | 2026-10-15 | atama plus | 会社の技術ブログ | Zenn | <https://zenn.dev/atamaplus/articles/2c9538a721c613> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-57 | HTTPキャッシュに学ぶ、無理のないドキュメント更新運用 | 2022-05-09 | LAPRAS | 会社の技術ブログ | Zenn | <https://zenn.dev/lapras_inc/articles/documentation_inspired_by_http_cache> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-58 | OKFやDiátaxisを活用してDevinによるお問い合わせ対応をしている話 | 2026-08-27 | エムスリー | 会社の技術ブログ | エムスリーテックブログ | <https://www.m3tech.blog/entry/2026/08/27/100000> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-59 | ドメイン知識の多い、中規模自社サービスのオンボーディングの工夫 | 2022-03-24 | ペライチ | 会社の技術ブログ | Zenn | <https://zenn.dev/peraichi_blog/articles/01fyrcrb15z7arg3whf0v3qt08> | 2026-12-25 | MT-PM-17 |
| SRC-A-pm-60 | 大規模案件のSlackにAI社員3人を常駐させたら、2年目が参画1週間で設計根本に踏み込んだ | 2026-04-28 | NTTデータ | 会社の技術ブログ | Zenn | <https://zenn.dev/nttdata_tech/articles/bf6b694144e55a> | 2026-12-25 | MT-PM-18 |
| SRC-A-pm-61 | 社内ドキュメントはなぜ更新されないのか？情報の鮮度を最小限の運用負荷で維持する「イミュータブルドキュメントモデル」のススメ | 2023-10-16 | カケハシ | 会社の技術ブログ | KAKEHASHI Tech Blog | <https://kakehashi-dev.hatenablog.com/entry/2023/10/16/100000> | 2026-12-25 | MT-PM-18 |
| SRC-A-pm-62 | プロジェクトに浅瀬を作る | 2022-03-28 | ゆめみ | 会社の技術ブログ | Zenn | <https://zenn.dev/yumemi_inc/articles/safety-project> | 2026-12-25 | MT-PM-18 |
| SRC-A-pm-63 | セルフオンボーディングのすゝめ | 2024-03-18 | Ubie | 会社の技術ブログ | Zenn | <https://zenn.dev/ubie_dev/articles/d925378945f0c2> | 2026-12-25 | MT-PM-17 |
| SRC-A-rq-01 | Manage Requirements Changes | 版の日付なし（取得 2026-12-25） | ReqView | 会社の技術ブログ | 製品の文書（ReqView） | <https://www.reqview.com/doc/change-management/> | 2026-12-25 | MT-RQ-07 |
| SRC-A-pm-90 | 【入門】システム開発工程の流れ、各工程の定義 | 2024-07-28 | 個人-84 | 個人 | Qiita | <https://qiita.com/otomaru97/items/1b87a921a573cb2b1bd7> | 2026-12-25 | MT-PM-30 |
| SRC-A-pm-91 | 新人向け：実務で理解するウォーターフォール型システム開発プロセス | 2026-07-25 | 個人-85 | 個人 | Qiita | <https://qiita.com/ikkei002/items/0820e9bb4bfef72a6b17> | 2026-12-25 | MT-PM-30 |
| SRC-A-ds-01 | システム構造をどう決めるか ── アーキテクチャ設計の意思決定プロセス | 2026-04-28 | 個人-34 | 個人 | Qiita | <https://qiita.com/ryucciarati/items/ba691da29e8d012dfe55> | 2026-12-24 | MT-DS-04 |
| SRC-A-ds-02 | エラーレスポンス設計の現在地2026 | 2026-08-14 | 個人-35 | 個人 | Qiita | <https://qiita.com/tatsuya582/items/e5c56a2f7b976cfc17ea> | 2026-12-24 | MT-DS-07 |
| SRC-A-ds-03 | APIエラーレスポンスを標準化する - RFC9457移行で得られる5つのメリット | 2025-12-08 | 個人-36 | 個人 | Qiita | <https://qiita.com/horin0211/items/38ece47b8465763c25a7> | 2026-12-24 | MT-DS-07 |
| SRC-A-ds-04 | RFC 9457 Problem DetailsをGoでClean Architectureで実装する | 2026-01-27 | 個人-37 | 個人 | Zenn | <https://zenn.dev/okamyuji/articles/rfc9457-go-clean-architecture> | 2026-12-24 | MT-DS-07 |
| SRC-A-ds-05 | Oxlint + Oxfmt で規約をコード化するモノレポ運用 | 2026-10-20 | REALITY | 会社の技術ブログ | Zenn | <https://zenn.dev/reality_tech/articles/oxc-monorepo-20261006> | 2026-12-24 | MT-IM-01 |
| SRC-A-ds-06 | レビュー指摘の 9 割近くは人でなくてよかった ― AI が書いたコードの確認を効率化する | 2026-12-02 | LITALICO | 会社の技術ブログ | Zenn | <https://zenn.dev/litalico/articles/f304a9623bc3cf> | 2026-12-24 | MT-IM-01 |
| SRC-A-ds-07 | レビューの口伝を40ルールに棚卸ししてAIレビューに載せた | 2026-10-07 | e-dash | 会社の技術ブログ | Zenn | <https://zenn.dev/edash_tech_blog/articles/c52409a3d6fa12> | 2026-12-24 | MT-IM-01・MT-IM-02 |
| SRC-A-ds-08 | AI時代の品質分析って既存指標だけではもう評価できないのではと思った話 | 2026-10-05 | 個人-38 | 個人 | Qiita | <https://qiita.com/ike_s_muramatsu/items/96fb44388a84c2464416> | 2026-12-24 | CU-05・MT-RV-02 |
| SRC-A-ds-09 | TISのレビュー記録表テンプレ＆サンプルが役立ちそうなので紹介しておく | 2024-09-15 | 個人-39 | 個人 | Qiita | <https://qiita.com/otomaru97/items/a5beb2a11f04e40ecb42> | 2026-12-24 | CU-04・MT-RV-02 |
| SRC-A-ds-10 | 品質保証部門の陳腐化。そして陳腐化した品質保証は品質を悪化させる | 2024-01-10 | 個人-40 | 個人 | はてブ経由（個人ブログ） | <https://goyoki.hatenablog.com/entry/2024/01/10/225015> | 2026-12-24 | MT-RV-02 |
| SRC-A-ds-12 | 「テストケース数やバグ検出数は妥当？」こんな悩みをゾーン分析で解決してみた | 2024-11-27 | アソビュー | 会社の技術ブログ | はてブ経由（tech.asoview.co.jp） | <https://tech.asoview.co.jp/entry/2024/11/27/180835> | 2026-12-24 | CU-14・MT-RV-03・MT-TS-10 |
| SRC-A-ds-13 | 「QAが最後の砦」になっているチームへ ── 不具合を上流で見つけるための品質スコアの作り方 | 2026-12-22 | ZOZO | 会社の技術ブログ | はてブ経由（techblog.zozo.com） | <https://techblog.zozo.com/entry/measuring-quality-with-score> | 2026-12-24 | CU-16・MT-RV-03・MT-RV-05・MT-RV-07・MT-TS-05・MT-TS-09・MT-TS-10 |
| SRC-A-ds-14 | AIでODC分析を多軸化：不具合を開発プロセス改善のセンサーにする | 2026-09-17 | 個人-41 | 個人 | Qiita | <https://qiita.com/mura_beng/items/8c5c9657cc50b7279347> | 2026-12-24 | MT-RV-05 |
| SRC-A-ds-15 | 元ミュージシャンが転職しODC分析を活用してみた件 | 2022-12-13 | 個人-42 | 個人 | Qiita | <https://qiita.com/jpg/items/ac65dd86135aaae86cc0> | 2026-12-24 | MT-RV-05 |
| SRC-A-ds-16 | AI駆動開発の品質管理 ― 確かめる工程にも品質をつくり込む | 2026-12-07 | 個人-43 | 個人 | Qiita | <https://qiita.com/masa-see/items/c712f806097f7e8939cb> | 2026-12-24 | MT-RV-07 |
| SRC-A-ds-17 | 『言葉ダイエット』から学ぶ、伝わる文章の書き方 －読み手を意識した文章術－ | 2025-07-31 | ランサーズ | 会社の技術ブログ | Zenn | <https://zenn.dev/lancers/articles/d7d062328155d0> | 2026-12-24 | MT-WR-01 |
| SRC-A-ds-18 | 「テクニカルライティング」で、伝わる文章を書くコツ | 2024-12-09 | トラストバンク | 会社の技術ブログ | はてブ経由（tech.trustbank.co.jp） | <https://tech.trustbank.co.jp/entry/20241210/technical-writing> | 2026-12-24 | MT-WR-01 |
| SRC-A-ds-19 | テクニカルライティング【短い文章】 | 2025-07-19 | 個人-44 | 個人 | Qiita | <https://qiita.com/MRIkaito/items/fa287df960539646383e> | 2026-12-24 | MT-WR-01 |
| SRC-A-ds-20 | ヒューリスティック評価でUIをレビューできるようになる | 2026-12-02 | 個人-45 | 個人 | Qiita | <https://qiita.com/yagita-29/items/63c350eff2b981ff36d9> | 2026-12-24 | MT-UI-01 |
| SRC-A-ds-21 | AIによるヒューリスティック評価の精度検証：Webサイト画像1枚からどこまで分析できるのか | 2025-12-18 | Insight Edge | 会社の技術ブログ | はてブ経由（techblog.insightedge.jp） | <https://techblog.insightedge.jp/entry/ai-heuristic-evaluation> | 2026-12-24 | MT-UI-01 |
| SRC-A-ds-22 | ヒューリスティック評価をゲームQAでやってみた | 2024-12-05 | 個人-46 | 個人 | Qiita | <https://qiita.com/mountainQ/items/aa06705069a5efb64ec0> | 2026-12-24 | MT-UI-01 |
| SRC-A-ds-23 | デジタル庁デザインシステムは導入先のローカル仕様を定義してから使う | 2026-11-28 | 個人-47 | 個人 | Zenn | <https://zenn.dev/suwash/articles/digital-agency-go-jp-2026-p9_20261127> | 2026-12-24 | MT-UI-03 |
| SRC-A-ds-24 | デジタル庁デザインシステムを使って実装した感想 | 2024-03-26 | dotD | 会社の技術ブログ | Zenn | <https://zenn.dev/dotdtech_blog/articles/digitalgojp-designsystem-review> | 2026-12-24 | MT-UI-03 |
| SRC-A-ds-25 | デザインは見た目ではなく意思決定だった ─ フロントエンドエンジニアがデザインシステム導入で学び直したこと | 2026-10-30 | ファインディ | 会社の技術ブログ | 会社の技術ブログ | <https://tech.findy.co.jp/entry/2026/10/30/070000> | 2026-12-24 | MT-UI-03 |
| SRC-A-ds-26 | QAエンジニアが挑むユーザビリティテスト：気づきと学びの記録 | 2024-12-23 | Ubie | 会社の技術ブログ | Zenn | <https://zenn.dev/ubie_dev/articles/d5222c1459536a> | 2026-12-24 | MT-UI-05 |
| SRC-A-ds-27 | ユーザビリティテストの勉強会で思考発話法をやった話 | 2024-05-27 | SODA | 会社の技術ブログ | Zenn | <https://zenn.dev/team_soda/articles/d70f75eb85c2a7> | 2026-12-24 | MT-UI-05 |
| SRC-A-ds-28 | Claude Codeで半年分のレビュー指摘を分類してみた | 2026-10-28 | ポート | 会社の技術ブログ | Zenn | <https://zenn.dev/port_inc/articles/a4bc3b39f44459> | 2026-12-24 | CU-04 |
| SRC-A-ds-29 | 幅広い範囲に適応可能なレビュー記録表の指摘分類について検討 | 2016-09-14 | 個人-48 | 個人 | Qiita | <https://qiita.com/_Nanagin/items/df0896f50deda47874ee> | 2026-12-24 | CU-04 |
| SRC-A-ds-30 | コードレビュー指摘300件を3ヶ月分類したら効いていたのは2種類だけだった | 2026-07-04 | 個人-49 | 個人 | Zenn | <https://zenn.dev/kenimo49/articles/code-review-300-comments-2-effective-categories> | 2026-12-24 | MT-IM-02 |
| SRC-A-ds-31 | AI時代のコードレビューで大切にしたいこと | 2026-12-15 | iimon | 会社の技術ブログ | 会社の技術ブログ | <https://tech.iimon.co.jp/entry/2026/12/15> | 2026-12-24 | MT-IM-02 |
| SRC-A-ds-32 | ソフトウェアテストの品質を測るためのメトリクス | 2021-12-01 | 個人-50 | 個人 | Qiita | <https://qiita.com/momotar47279337/items/e608f80d0faf862c64e1> | 2026-12-24 | CU-05 |
| SRC-A-ds-33 | 基本設計について | 2023-01-14 | 個人-51 | 個人 | Qiita | <https://qiita.com/hukuryo/items/97797a91d7e2ee0bcabc> | 2026-12-24 | CU-09・CU-13 |
| SRC-A-ds-34 | 【実践5】画面・帳票と、27点の設計書 — 実装から起こして顧客の様式に束ねる | 2026-10-22 | 個人-52 | 個人 | Qiita | <https://qiita.com/SeckeyJP/items/4d016d2dc52c4074189c> | 2026-12-24 | CU-09・CU-10 |
| SRC-A-ds-35 | Markdownで「お客さんに出せる仕様書」を作る ― VS Code + MPE + MkDocs + AI活用の工夫 | 2026-10-08 | 個人-53 | 個人 | Qiita | <https://qiita.com/mosyawo/items/f68ac5956a901160747f> | 2026-12-24 | CU-10 |
| SRC-A-ds-36 | 【Claude Code】Excel方眼紙の詳細設計書とどう向き合うか | 2026-03-05 | Accenture Japan | 会社の技術ブログ | Zenn | <https://zenn.dev/acntechjp/articles/35b8608e72dd4f> | 2026-12-24 | CU-12 |
| SRC-A-ds-37 | 僕はこうやって画面設計書を作ってる（Webシステムにおける簡潔な画面設計書の例） | 2015-06-23 | 個人-54 | 個人 | Qiita | <https://qiita.com/usugita_san/items/80da897afb4c7edab8a5> | 2026-12-24 | CU-12 |
| SRC-A-ds-38 | 我々はいつまでExcel方眼紙のメンテで疲弊し続けるのか | 2021-02-27 | 個人-55 | 個人 | Qiita | <https://qiita.com/mrin/items/a6a49eb5d871d8581cc6> | 2026-12-24 | CU-12 |
| SRC-A-ds-39 | システム開発に必要な資材について | 2026-08-08 | 個人-56 | 個人 | Qiita | <https://qiita.com/emarfkrow/items/4dd28e3a34ae7efc9b39> | 2026-12-24 | CU-13 |
| SRC-A-ds-40 | 詳細設計書って何をどう書くの？ | 2020-01-05 | 個人-57 | 個人 | Qiita | <https://qiita.com/pickles1413/items/38d650fc29bb6a6c070d> | 2026-12-24 | CU-13 |
| SRC-A-ds-41 | パワポ資料で「つい、やってしまう失敗」から学ぶ！ガチ改善テクニック14選 | 2023-06-15 | 個人-58 | 個人 | はてブ経由（個人ブログ） | <http://tomoyukiarasuna.com/tsuitsui14/> | 2026-12-24 | CU-23 |
| SRC-A-ds-42 | 「技術力」を「価値」に変えるエンジニアのプレゼン方法 | 2025-11-29 | 個人-59 | 個人 | Qiita | <https://qiita.com/SpaceCatDev/items/c903a6e01edb0f66bbd3> | 2026-12-24 | CU-23 |
| SRC-A-ds-43 | ADR を1年間書いてみた感想 | 2023-12-13 | 一休 | 会社の技術ブログ | はてブ経由（user-first.ikyu.co.jp） | <https://user-first.ikyu.co.jp/entry/2023/12/13/115112> | 2026-12-24 | MT-DS-02 |
| SRC-A-ds-44 | ADRをregoでlintする | 2026-11-03 | 個人-60 | 個人 | Zenn | <https://zenn.dev/babarot/articles/regomark-adr-checker> | 2026-12-24 | MT-DS-02 |
| SRC-A-ds-45 | AIが書く「読みづらいADR」に発狂しかけたので、ADRのガイドラインを作った | 2026-11-02 | TOKIUM | 会社の技術ブログ | Zenn | <https://zenn.dev/tokium_dev/articles/adr-authoring-guideline> | 2026-12-24 | MT-DS-02 |
| SRC-A-ds-46 | アーキテクチャ図、コードで書こう - C4モデル入門 | 2025-12-24 | ユニークビジョン | 会社の技術ブログ | Zenn | <https://zenn.dev/uniquevision/articles/625e00137b75af> | 2026-12-24 | MT-DS-01 |
| SRC-A-ds-47 | 「アーキテクチャ図はもう要らない」は本当か？ ── LLM時代のC4モデル再考 | 2026-03-06 | ユニークビジョン | 会社の技術ブログ | Zenn | <https://zenn.dev/uniquevision/articles/1ddf3a6ecb0ad7> | 2026-12-24 | MT-DS-01 |
| SRC-A-ts-01 | AI時代のUATにリスクベースドテストを適用する | 2026-11-12 | PIVOT | 会社の技術ブログ | Zenn | <https://zenn.dev/pivotmedia/articles/risk-based-testing-for-uat> | 2026-12-24 | MT-TS-04 |
| SRC-A-ts-02 | リスクベースドテストのアプローチを使って重篤なバグを早期に検出しホットフィックスを防いだ話 | 2025-05-26 | カカクコム | 会社の技術ブログ | 会社の技術ブログ | <https://tech-blog.tabelog.com/entry/risk-based-testing> | 2026-12-24 | MT-TS-04 |
| SRC-A-ts-03 | 開発組織に導入した「リスクベースドテスト」の活動まとめと今後の課題 | 2024-03-13 | 個人-61 | 個人 | Zenn | <https://zenn.dev/zef_etc/articles/257bb9e54de6d4> | 2026-12-24 | MT-TS-04 |
| SRC-A-ts-06 | バグ密度を通してバグとの向き合い方を変えた話 | 未確認 | 個人-62 | 個人 | Qiita | <https://qiita.com/aya_mon/items/826b96e40ae23e38cbc0> | 2026-12-24 | MT-TS-10・MT-TS-13 |
| SRC-A-ts-07 | Claude CodeとGitHub ActionsでFlakyテストをほぼゼロにした | 2026-02-13 | Zenn 運営チーム | 会社の技術ブログ | Zenn | <https://zenn.dev/team_zenn/articles/fix-flaky-tests-with-claude-code> | 2026-12-24 | CU-24 |
| SRC-A-ts-08 | さよなら Flaky Test！Devinと共に実現する、CI安定化への道 | 2025-07-16 | タイミー | 会社の技術ブログ | 会社の技術ブログ | <https://tech.timee.co.jp/entry/2025/07/16/100000> | 2026-12-24 | CU-24・MT-CI-04 |
| SRC-A-ts-09 | AIを活用したFlaky Testの原因分析と効率化：大規模サービスを支えるテスト安定化への取り組み | 2025-10-30 | カカクコム | 会社の技術ブログ | 会社の技術ブログ | <https://tech-blog.tabelog.com/entry/expand-thinking-with-ai-through-flaky-tests> | 2026-12-24 | CU-24・MT-CI-04 |
| SRC-A-ts-10 | Android / iOSアプリのE2Eテスト全部で250シナリオを自動化しました！ 第2回 不安定なテストと向き合う | 2022-12-02 | ココナラ | 会社の技術ブログ | Zenn | <https://zenn.dev/coconala/articles/a3a5e33cd1d982> | 2026-12-24 | MT-CI-04 |
| SRC-A-ts-11 | 境界値分析は本当に効くのか。28個のバグを仕込んで数えてみた | 2026-12-23 | 個人-63 | 個人 | Zenn | <https://zenn.dev/suda_worklab/articles/7384243e5623f7> | 2026-12-24 | MT-TS-03 |
| SRC-A-ts-12 | テスト計画書がコピペになる本当の理由 | 2026-07-17 | ビットキー | 会社の技術ブログ | Zenn | <https://zenn.dev/bitkey_dev/articles/test-plan-vs-strategy> | 2026-12-24 | MT-TS-01 |
| SRC-A-ts-13 | メルカリ ハロ リリースのQA戦略 | 2024-06-06 | メルカリ | 会社の技術ブログ | 会社の技術ブログ | <https://engineering.mercari.com/blog/entry/20240603-mercarihallo-releaseqastrategy/> | 2026-12-24 | MT-TS-01・MT-TS-05 |
| SRC-A-ts-14 | テスト自動化ツールを“リリース判定”に組み込んだら、チームのリリース文化が変わった話 | 2025-12-15 | Hacobu | 会社の技術ブログ | Zenn | <https://zenn.dev/hacobu/articles/3790638f52a658> | 2026-12-24 | MT-TS-05 |
| SRC-A-ts-15 | 50分のふりかえり（スプリント・レトロスペクティブ）の議論時間を 2 倍に改善した話 | 2022-12-17 | ログラス | 会社の技術ブログ | Zenn | <https://zenn.dev/loglass/articles/e003bcf5338136> | 2026-12-24 | MT-KZ-03 |
| SRC-A-ts-16 | スプリントレトロスペクティブ導入で見えた、継続的改善文化の醸成 | 2024-09-20 | AI Shift | 会社の技術ブログ | Zenn | <https://zenn.dev/aishift/articles/c985a74cd0c910> | 2026-12-24 | MT-KZ-03 |
| SRC-A-ts-17 | スクラムを導入してチーム状態を可視化し持続可能なチームを目指す | 2023-04-05 | ZOZO | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.zozo.com/entry/measure-sre-scrum> | 2026-12-24 | MT-KZ-03 |
| SRC-A-ts-18 | コード行数を測ることは無意味か？AI時代に振り返る「開発指標の向き合い方」【九州大学・亀井教授】 | 2026-07-27 | レバテック | 会社の技術ブログ | はてブ経由（レバテックLAB のインタビュー） | <https://levtech.jp/media/detail_898/> | 2026-12-24 | MT-KZ-04 |
| SRC-A-ts-19 | 品質保証者の憂鬱「そこのあなた、無闇にメトリクスを増やしていませんか？」 | 2023-08-03 | 豆蔵 | 会社の技術ブログ | 会社の技術ブログ | <https://developer.mamezou-tech.com/blogs/2023/08/03/melancholy-of-qaer-07/> | 2026-12-24 | MT-KZ-04 |
| SRC-A-ts-20 | 品質定量化と信頼度成長モデル｜デキるPMのソフトウェア信頼性評価と品質保証の進め方 | 2025-08-26 | 豆蔵 | 会社の技術ブログ | 会社の技術ブログ | <https://developer.mamezou-tech.com/blogs/2025/08/26/pm_quality_quantification_and_reliability_growth_model/> | 2026-12-24 | MT-TS-09 |
| SRC-A-ts-21 | テスト報告書・信頼度成長曲線による潜在バグの推定 | 2021-07-14 | 個人-64 | 個人 | はてブ経由（個人ブログ） | <https://qa-kobe.com/software-test/softwar-reliability-growth-model> | 2026-12-24 | MT-TS-09 |
| SRC-A-ts-22 | 15分かかっていたCIを数分に — 内訳を測り、ランナーは同じコミットで並べて比べ、テストを3シャードに分けた | 2026-11-25 | Rehab for JAPAN | 会社の技術ブログ | Zenn | <https://zenn.dev/rehabforjapan/articles/ci-runner-compare-test-shards-202611> | 2026-12-24 | MT-CI-01 |
| SRC-A-ts-23 | 8,706回のINSERTがCIを殺していた — Rails CI 55%短縮の全手順 | 2026-03-24 | GMOペパボ | 会社の技術ブログ | Zenn | <https://zenn.dev/pepabo/articles/ci-speedup-rails-infra-and-app> | 2026-12-24 | MT-CI-01 |
| SRC-A-ts-24 | 頑張りすぎず、PlaywrightのCI実行時間を短縮した話 | 2025-06-24 | カミナシ | 会社の技術ブログ | 会社の技術ブログ | <https://kaminashi-developer.hatenablog.jp/entry/2025/06/24/playwright-ci-quick-wins> | 2026-12-24 | MT-CI-01 |
| SRC-A-ts-25 | ユニットテストってもう言わない！ CI/CD時代のテスト分類に最適なテストサイズという考え方 | 2024-06-05 | 個人-65 | 個人 | Zenn | <https://zenn.dev/koduki/articles/e0f8824adbe0e9> | 2026-12-24 | MT-CI-03 |
| SRC-A-ts-26 | バグの優先度判断基準/フローの適正化をスコアリングで行った話 | 2025-12-24 | atama plus | 会社の技術ブログ | Zenn | <https://zenn.dev/atamaplus/articles/92a01f4a878204> | 2026-12-24 | CU-14・CU-16 |
| SRC-A-ts-27 | ポストモーテムで大切にしているたった一つのこと | 2024-12-09 | atama plus | 会社の技術ブログ | Zenn | <https://zenn.dev/atamaplus/articles/7bf92415bf6691> | 2026-12-24 | MT-TS-11 |
| SRC-A-ts-28 | QAがポストモーテムに挑戦して開発チームへ展開してみた話 | 2025-09-19 | エス・エム・エス | 会社の技術ブログ | 会社の技術ブログ | <https://tech.bm-sms.co.jp/entry/2025/09/19/110000> | 2026-12-24 | MT-TS-11 |
| SRC-A-ts-29 | テストはどこまで書けば十分か？分岐カバレッジ × ミューテーションテストで定義した「条件付き100%」という完了基準 | 2026-12-15 | カカクコム | 会社の技術ブログ | 会社の技術ブログ | <https://tech-blog.tabelog.com/entry/advent-calendar-20261215> | 2026-12-24 | MT-TS-13 |
| SRC-A-ts-30 | テストカバレッジ100%を実践した結果、100%を目指さない方がいいと理解した | 2021-06-13 | 個人-66 | 個人 | Zenn | <https://zenn.dev/ikemo/articles/test-coverage-100-percent> | 2026-12-24 | MT-TS-13 |
| SRC-A-ts-31 | QA不要論に、エビデンス文化のほうから返事をする | 2026-05-21 | 個人-67 | 個人 | Zenn | <https://zenn.dev/yuden/articles/qa-not-needed-reply> | 2026-12-24 | CU-15 |
| SRC-A-ts-32 | AIにE2Eテストのエビデンス収集を任せて5回やり直した話 | 2026-02-18 | 個人-68 | 個人 | Zenn | <https://zenn.dev/atani/articles/claude-code-e2e-evidence-difficulty> | 2026-12-24 | CU-15 |
| SRC-A-ts-33 | なぜなぜ分析で課題改善 | 2025-03-14 | アスエネ | 会社の技術ブログ | Zenn | <https://zenn.dev/asuene/articles/f0b9e9e40f41a2> | 2026-12-24 | CU-17 |
| SRC-A-ts-34 | ソフトウェア開発で「なぜなぜ分析」はアンチパターン | 2026-01-24 | 個人-69 | 個人 | はてブ経由（個人ブログ） | <https://agnozingdays.hatenablog.com/entry/2026/01/24/170000> | 2026-12-24 | CU-17 |
| SRC-A-ts-35 | 「Ask What, not Why」 失敗したときに自信を失いかけたら実行しているメンタル転落回避術 | 2023-08-23 | マネーフォワード | 会社の技術ブログ | 会社の技術ブログ | <https://moneyforward-dev.jp/entry/2023/08/23/regain-confidence-with-ask-what-not-why> | 2026-12-24 | CU-17 |
| SRC-A-ts-36 | なぜTDDでは、わざわざテストを失敗させるのか？ | 2026-08-13 | 個人-80 | 個人 | Zenn | <https://zenn.dev/henyo245/articles/47e0a4d108553f> | 2026-12-25 | MT-IM-06 |
| SRC-A-ts-37 | AI時代なのに、なぜ私たちは昔の開発手法に戻っているのか？ | 2026-11-26 | 個人-81 | 個人 | Qiita | <https://qiita.com/figueiredoluiz/items/be77af87766215ef1055> | 2026-12-25 | MT-IM-06 |
| SRC-A-ts-38 | 重複率0%でも安心できない？Cucumberのステップ定義に潜む重複を見つける | 2026-10-15 | 個人-81 | 個人 | Qiita | <https://qiita.com/figueiredoluiz/items/6337f9c909fe0f60e7c2> | 2026-12-25 | MT-TS-14 |
| SRC-A-ts-39 | TDD を指示すると設計は良くなる説は本当か？Claude Code で実験してみた | 2026-12-06 | 個人-82 | 個人 | 個人のブログ | <https://blog.kuniwak.com/entry/tdd-expt> | 2026-12-25 | MT-IM-06 |
| SRC-A-ts-40 | 素のClaude CodeとTDDで初見のお題に挑む ― TDDBC仙台11thのセッションログを公開 | 2026-10-28 | 個人-83 | 個人 | はてなブログ | <https://t-wada.hatenablog.jp/entry/red-green-tdd-with-claude-code-202610> | 2026-12-25 | MT-IM-06 |
| SRC-A-ts-41 | AI 駆動開発で「設計」はどこに書くのか ― 振る舞いをテストで検証できる「仕様」にしてみる | 2026-09-29 | ソフトバンク | 会社の技術ブログ | Zenn | <https://zenn.dev/softbank/articles/6f98cf7c4ebfd3> | 2026-12-25 | MT-TS-14 |
| SRC-A-ts-42 | 1 行渡すと Claude Code が 1 時間自走する ─ E2E テスト駆動で新機能を作らせた話 | 2026-05-28 | カンリー | 会社の技術ブログ | Zenn | <https://zenn.dev/canly/articles/c7da70a520d1b8> | 2026-12-25 | MT-TS-14 |
| SRC-A-ts-50 | システムテスト（総合テスト）とは？その目的・観点・種類、実務で使える手順について解説 | 2026-12-18 | SHIFT | 会社の技術ブログ | 会社の技術ブログ | <https://service.shiftinc.jp/column/4740/> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-51 | 結合テストとは｜その意味や目的、種類、実施方式などを紹介 | 2023-03-07 | AGEST | 会社の技術ブログ | 会社の技術ブログ | <https://agest.co.jp/column/2021-10-29/> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-52 | テストレベルを正しく理解しよう 〜何をどのレベルでテストすべきなのか？〜 | 2026-12-20 | 個人-90 | 個人 | note | <https://note.com/yumotsuyo/n/nb23c3140ac3e> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-53 | 【技術屋の思考ログ | 2026-03-17 | 個人-91 | 個人 | Zenn | <https://zenn.dev/uragasumi25/articles/36df63371706f4> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-54 | 外部パートナーとのAPI連携時に気をつけるポイント | 2022-09-13 | 10X | 会社の技術ブログ | 会社の技術ブログ | <https://product.10x.co.jp/entry/partner-api-development-guide> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-55 | 複数システムにまたがる結合テストを自動化した話 | 2026-12-13 | 個人-92 | 個人 | Zenn | <https://zenn.dev/tasuku_lab280/articles/38d9d0288f7d2c> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-56 | シナリオテストとは？業務をどうやって分解していくの？ | 2023-06-23 | SHIFT | 会社の技術ブログ | 会社の技術ブログ | <https://service.shiftinc.jp/column/8498/> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-57 | LocalStackとWireMockで段階的な結合テストをする | 2026-06-18 | 個人-93 | 個人 | Zenn | <https://zenn.dev/tonbi_attack/articles/627ddc237e94f6> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-58 | ウォーターフォールを見直して自チームに最適化した開発フローを構築する | 2024-08-14 | カンム | 会社の技術ブログ | 会社の技術ブログ | <https://tech.kanmu.co.jp/entry/2024/08/14/153933> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-59 | テスト種別カタログ（テスト種別＆テスト観点カタログ 第1.3版） | 2022-03-31 | TIS | 会社の技術ブログ | 会社の技術ブログ | <https://raw.githubusercontent.com/Fintan-contents/testing-viewpoint/master/docs/テスト種別カタログ.pdf> | 2026-12-25 | MT-TS-15 |
| SRC-A-ts-60 | WireMockを使用した外部接続APIのモック化 | 2026-01-28 | WealthNavi | 会社の技術ブログ | Zenn | <https://zenn.dev/wn_engineering/articles/00db6555658d70> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-61 | 本番APIの揺らぎをレコーディングして再現する──WireMock×NLB×EC2で構築した負荷テスト基盤 | 2025-12-11 | Sun Asterisk | 会社の技術ブログ | Zenn | <https://zenn.dev/sun_asterisk/articles/wiremock-nlb-loadtest> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-62 | OpenAPI(Swagger)からモックサーバーを作成できるPrismまとめ | 2021-03-19 | 個人-140 | 個人 | Zenn | <https://zenn.dev/wim/articles/prism_mock_server_from_swagger> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-63 | Dockerを活用してOpenAPI(Swagger UI, ReDoc)とPrismでAPIドキュメントとモックサーバーを爆速で作る | 2023-05-01 | 個人-141 | 個人 | Zenn | <https://zenn.dev/kigi/articles/bb446df063ff54> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-64 | Web・API・Windowsアプリのネットワーク異常系テストのツールと使い分け | 2026-11-24 | Nishika | 会社の技術ブログ | Zenn | <https://zenn.dev/team_nishika/articles/2e9c34a33618c5> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-65 | Toxiproxy ネットワークとシステムの状態をシミュレートするプロクシーサーバのメモ | 2016-07-07 | 個人-142 | 個人 | Qiita | <https://qiita.com/hiroysato/items/90cf4f5a1f01f16c4868> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-66 | テスト用途のSFTP/FTPS/FTPサーバーを単独で起動するdocker-compose.ymlの例 | 2018-10-25 | 個人-143 | 個人 | Qiita | <https://qiita.com/miyanaga/items/37d4e1632e575c83a745> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-67 | DockerでSTFP検証用のコンテナを用意し、LaravelでSFTPをする | 2021-07-05 | 個人-144 | 個人 | Zenn | <https://zenn.dev/marushin/articles/6aa0136bd5c330> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-68 | マイクロサービスの契約テスト戦略：Pact導入判断からCI/CD統合まで | 2026-04-20 | 個人-145 | 個人 | Zenn | <https://zenn.dev/miyan/articles/ci-pact-contract-testing-guide> | 2026-12-25 | MT-TS-16 |
| SRC-A-ts-69 | マイクロサービスアーキテクチャに効く！テスト技法 サービス間インターフェースのテスト CDCテスト 概要編 | 未確認 | オージス総研 | 会社の技術ブログ | 会社の技術ブログ | <https://www.ogis-ri.co.jp/otc/hiroba/technical/microservices-test/part1.html> | 2026-12-25 | MT-TS-16 |
| SRC-A-op-01 | AI 診断で出た緊急・高21件中6件は OWASP ASVS の1項目だった。せめて L1 は要件に入れたい話（2026年版） #AWS - Qiita | 2026-11-12 | 個人-70 | 個人 | Qiita | <https://qiita.com/ntaka329/items/012ad27328ecaae1c469> | 2026-12-24 | MT-SC-01 |
| SRC-A-op-02 | 個人開発でOWASP ASVS L1の全70件を評価した。「適合」と言うまでが難しかった | 2026-12-23 | 個人-71 | 個人 | Zenn | <https://zenn.dev/suna/articles/4b1a0c3009efbc> | 2026-12-24 | MT-SC-01 |
| SRC-A-op-03 | AIエージェントにセキュリティ要件をどこまで任せられるか — ASVSで仕分けたら3種類しかなかった | 2026-09-09 | クロステック・マネジメント | 会社の技術ブログ | Zenn | <https://zenn.dev/xtm_blog/articles/asvs-agent-security-decision-triage> | 2026-12-24 | MT-SC-01 |
| SRC-A-op-04 | チームではじめる脅威モデリング | 2026-12-09 | DMM.com | 会社の技術ブログ | Zenn | <https://zenn.dev/dmmdata/articles/a4e16cd3abb93f> | 2026-12-24 | MT-SC-03 |
| SRC-A-op-05 | 脅威モデリングを始めてみました - セキュリティリスク分析の第一歩 | 2025-12-06 | Luup | 会社の技術ブログ | Zenn | <https://zenn.dev/luup_developers/articles/sre-niwa-20251206> | 2026-12-24 | MT-SC-03 |
| SRC-A-op-06 | SaaS向け脅威モデリングの実践方法 | 2025-11-01 | 個人-72 | 個人 | Zenn | <https://zenn.dev/12ban/articles/e91584e1e70bdd> | 2026-12-24 | MT-SC-03 |
| SRC-A-op-07 | 脆弱性診断を外部委託したときの手順をまとめてみる | 2024-12-13 | MICIN | 会社の技術ブログ | Zenn | <https://zenn.dev/micin/articles/f8b71a59d9cab5> | 2026-12-24 | MT-SC-08 |
| SRC-A-op-08 | 自動脆弱性診断ツールの導入と効率化の取り組み - Cybozu Inside Out ｜ サイボウズエンジニアのブログ | 2025-05-29 | サイボウズ | 会社の技術ブログ | 会社の技術ブログ | <https://blog.cybozu.io/entry/2025/05/30/080000> | 2026-12-24 | MT-SC-08 |
| SRC-A-op-09 | マルチプロダクトのセキュリティを担保する Production Readiness Check のススメ - カミナシ エンジニアブログ | 2025-05-16 | カミナシ | 会社の技術ブログ | 会社の技術ブログ | <https://kaminashi-developer.hatenablog.jp/entry/2025/05/16/090000> | 2026-12-24 | MT-SC-08 |
| SRC-A-op-10 | 大規模メンテナンスを振り返る 〜「やってよかった」準備集 - エムスリーテックブログ | 2025-09-23 | エムスリー | 会社の技術ブログ | 会社の技術ブログ | <https://www.m3tech.blog/entry/2025/09/23/150000> | 2026-12-24 | CU-18・CU-19・MT-MG-10 |
| SRC-A-op-11 | 食べログの大規模販売管理システムを財務会計SaaSシステムに置き換えた話 - Tabelog Tech Blog | 2024-07-08 | カカクコム | 会社の技術ブログ | 会社の技術ブログ | <https://tech-blog.tabelog.com/entry/zuora-project-path-to-subscription-model> | 2026-12-24 | MT-MG-09・MT-MG-10 |
| SRC-A-op-12 | ZOZOTOWNの基幹データベースをリプレースした話 - ZOZO TECH BLOG | 2023-03-29 | ZOZO | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.zozo.com/entry/replace-zozo-databases> | 2026-12-24 | CU-18・CU-21・MT-OP-06 |
| SRC-A-op-13 | もう二度とやりたくない。でも、絶対にやったほうがいい｜基幹システムを切り替えて2週間、開発速度は約38倍になった | 2026-09-28 | 個人-73 | 個人 | note | <https://note.com/chankawa919/n/n4f6ed975202d> | 2026-12-24 | CU-18・CU-21・MT-MG-05・MT-MG-10 |
| SRC-A-op-14 | DB移行の最終工程：切り戻し（Rollback）設計の「3つのシナリオ」 | 2026-01-23 | 個人-74 | 個人 | Zenn | <https://zenn.dev/henry/articles/69d3df44a62171> | 2026-12-24 | CU-19 |
| SRC-A-op-15 | 不具合ゼロのシステムは存在しない──「残っていても出す」を決めるリリース判定基準とGo/No-Go判定表 #テスト - Qiita | 2026-12-16 | 個人-75 | 個人 | Qiita | <https://qiita.com/TH_stickey/items/9aab980ae2b0388a3d03> | 2026-12-24 | CU-19 |
| SRC-A-op-16 | 現新比較の「流していない入力」を SMT ソルバーで調べる ― COBOL→Java リライトの検証 #spring - Qiita | 2026-12-03 | 個人-76 | 個人 | Qiita | <https://qiita.com/k7-goto/items/588295996f96381b31b6> | 2026-12-24 | MT-MG-09 |
| SRC-A-op-17 | 【COBOL現新移行検証①】マニュアルに書いていない非互換とどう向き合うか | 2026-02-20 | NTTデータ | 会社の技術ブログ | Zenn | <https://zenn.dev/nttdata_tech/articles/f0610fa39d5bb8> | 2026-12-24 | MT-MG-09 |
| SRC-A-op-18 | 『毎月保守費を払ってるのに、なぜ別見積もりなの？』レセコン・ネットワーク保守契約で確認したい5つの線引き | 2026-12-18 | 個人-77 | 個人 | note | <https://note.com/shintar0_pm/n/nc4750fdd2525> | 2026-12-24 | MT-OP-02 |
| SRC-A-op-19 | 故障がなくても保守費は見直せる。必要な対応範囲を確認する | 2026-11-18 | 個人-78 | 個人 | note | <https://note.com/shingeki_saisei/n/n257cbfa3e3f0> | 2026-12-24 | MT-OP-02 |
| SRC-A-op-20 | WEARにおけるSLOを用いた信頼性改善の取り組み - ZOZO TECH BLOG | 2022-09-26 | ZOZO | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.zozo.com/entry/wear-slo-operation> | 2026-12-24 | MT-OP-03 |
| SRC-A-op-21 | SLOの導入は早ければ早いほどよい 〜FAANSの事例とその効果〜 - ZOZO TECH BLOG | 2024-11-20 | ZOZO | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.zozo.com/entry/slo-practice-in-faans> | 2026-12-24 | MT-OP-04・MT-OP-08 |
| SRC-A-op-22 | たった2ヶ月半でSLOを導入して事業判断に影響を与えた話 - Adwaysエンジニアブログ | 2022-01-14 | アドウェイズ | 会社の技術ブログ | 会社の技術ブログ | <https://blog.engineer.adways.net/entry/2022/01/14/160000> | 2026-12-24 | MT-OP-03 |
| SRC-A-op-23 | エラーバジェット枯渇時のプロダクションフリーズ運用マニュアル | 2022-02-28 | LAPRAS | 会社の技術ブログ | Zenn | <https://zenn.dev/lapras_inc/articles/production_freeze_manual> | 2026-12-24 | MT-OP-03 |
| SRC-A-op-24 | サービスレベル設計として捉える非機能の考え方 ｜ フューチャー技術ブログ | 2026-11-01 | フューチャー | 会社の技術ブログ | 会社の技術ブログ | <https://future-architect.github.io/articles/20261102a/> | 2026-12-24 | MT-OP-04・MT-OP-09 |
| SRC-A-op-25 | SREチームでポストモーテムを1年半運用してみた - KAYAC Engineers' Blog | 2022-03-22 | カヤック | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.kayac.com/sre-postmortem> | 2026-12-24 | MT-OP-05 |
| SRC-A-op-26 | ポストモーテムを5工程に分解して仕組み化してみた | 2026-09-11 | カンリー | 会社の技術ブログ | Zenn | <https://zenn.dev/canly/articles/2db7ff0e9ab268> | 2026-12-24 | MT-OP-05 |
| SRC-A-op-27 | SREチームでポストモーテムを始めてみた | 2025-10-06 | GMOメディア | 会社の技術ブログ | Zenn | <https://zenn.dev/gmomedia/articles/first-postmortem> | 2026-12-24 | MT-OP-05 |
| SRC-A-op-28 | メルペイにおける6年間のインシデント対応・管理で直面した課題と改善 ｜ メルカリエンジニアリング | 2025-06-19 | メルカリ | 会社の技術ブログ | 会社の技術ブログ | <https://engineering.mercari.com/blog/entry/20250617-56adf5904e/> | 2026-12-24 | CU-22 |
| SRC-A-op-29 | インシデント対応の属人化に、障害対応訓練で立ち向かっている - tebiki Tech Blog | 2026-08-07 | tebiki | 会社の技術ブログ | 会社の技術ブログ | <https://techblog.tebiki.co.jp/2026/08/07/163000> | 2026-12-24 | CU-22 |
| SRC-A-op-30 | アップデートは計画的に ｜ Jenkins運用未経験の二人チームがJenkinsを任せられるようになるまで - MonotaRO Tech Blog | 2023-11-07 | MonotaRO | 会社の技術ブログ | 会社の技術ブログ | <https://tech-blog.monotaro.com/entry/2023/11/07/090000> | 2026-12-24 | MT-OP-06 |
| SRC-A-op-31 | 開発と保守・運用の分業は個別ミッションの遂行手段にコンフリクトを生じさせやすい | 2023-11-27 | 個人-79 | 個人 | はてブ経由（個人ブログ） | <https://mtx2s.hatenablog.com/entry/2023/11/27/211814> | 2026-12-24 | MT-OP-06 |
| SRC-A-op-32 | GCPの権限追加に関するトイル削減事例について、課題解決の一連の流れを紹介 - Speee DEVELOPER BLOG | 2025-12-05 | Speee | 会社の技術ブログ | 会社の技術ブログ | <https://tech.speee.jp/entry/identifying-sre-toil> | 2026-12-24 | MT-OP-07・MT-OP-09 |
| SRC-A-op-33 | アジャイル開発×SRE視点で考える_トイル管理 | 2025-12-19 | NTTデータ | 会社の技術ブログ | Zenn | <https://zenn.dev/nttdata_tech/articles/7f55f158e632e0> | 2026-12-24 | MT-OP-07 |
| SRC-A-op-34 | AI経由でも依頼可能なデータパッチ適用基盤をGitHub Actionsで作ってトイル削減 | 2026-10-01 | Hubble | 会社の技術ブログ | Zenn | <https://zenn.dev/hubble/articles/462cfe34028fe3> | 2026-12-24 | MT-OP-07 |
| SRC-A-op-35 | 事業と組織の急成長を後押しするコーポレートエンジニアが実践している「ITIL4×Jira」による継続的改善 - Nealle Developer's Blog | 2025-12-04 | ニーリー | 会社の技術ブログ | 会社の技術ブログ | <https://nealle-dev.hatenablog.com/entry/2025/12/05/084610> | 2026-12-24 | MT-OP-08 |
| SRC-A-pm-80 | キックオフ前に決めておくべきこと | 2026-01-12 | 個人-120 | 個人 | Zenn | <https://zenn.dev/platinadata/articles/a822e687d7e40e> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-81 | システム開発の定例会議を改善する8つのプラクティス | 2026-09-28 | 個人-121 | 個人 | Qiita | <https://qiita.com/hideki/items/5e0fbe56b745854e4554> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-82 | 会議チケットでプロジェクトを動かす～議事録と課題をつなぐBacklog運用 | 2026-09-28 | 個人-122 | 個人 | Qiita | <https://qiita.com/tomo-kawa/items/a215c9677bdbabf35fd8> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-83 | 決定事項が議事録に残っているのに、なぜ実行されないのか | 2026-11-09 | 個人-123 | 個人 | Qiita | <https://qiita.com/kimdev/items/a32530746807fa8f2fe6> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-84 | プロジェクトキックオフのアジェンダ | 2017-05-20 | 個人-124 | 個人 | Qiita | <https://qiita.com/makky_tyuyan/items/16134d208ae129fd49ce> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-85 | アジャイルとウォータフォールの選択基準を考える | 2019-09-07 | 個人-121 | 個人 | Qiita | <https://qiita.com/hideki/items/b0bd5c01d685fdb31ca3> | 2026-12-25 | MT-PM-26 |
| SRC-A-pm-86 | [速習] システム開発契約 第2回 開発手法と契約の適合性 - ウォーターフォールとアジャイルの使い分け | 2025-06-17 | 個人-125 | 個人 | Qiita | <https://qiita.com/ShigemoriMasato/items/86beeb99a3588bb4d8ba> | 2026-12-25 | MT-PM-26 |
| SRC-A-pm-87 | 受託アジャイルを始めたい人から受けた相談とその回答 | 2022-11-28 | 個人-126 | 個人 | Qiita | <https://qiita.com/hamachi4708/items/dd9c19b991a4293b1d41> | 2026-12-25 | MT-PM-26 |
| SRC-A-pm-88 | 案件開始時に決めておくべき意思決定ルール 顧客確認待ちを減らすキックオフの合意事項 | 2026-05-09 | 株式会社テックエイド | 会社の技術ブログ | 会社の技術ブログ（テックエイド） | <https://techaide.jp/blog/decision-rules-to-set-at-project-start/> | 2026-12-25 | MT-PM-25 |
| SRC-A-pm-89 | 受託開発で開発開始時に確認すること | 2013-05-17 | クラスメソッド | 会社の技術ブログ | 会社の技術ブログ（DevelopersIO） | <https://dev.classmethod.jp/articles/contracted-development/> | 2026-12-25 | MT-PM-25 |
| SRC-A-ds-48 | システム開発の手戻りを防ぐ「成果物のつながり」完全ガイド｜画面設計・DB・テスト仕様書の整合性管理 | 2026-02-03 | 個人-127 | 個人 | note | <https://note.com/manabu_ikarashi/n/nf6e1bbf8d12c> | 2026-12-24 | MT-DS-12 |
| SRC-A-ds-49 | 要件定義書の成果物を1枚ずつ解説する記事がなかったので、架空のプロジェクトで自分でつくって解説します【システム化要件編・成果物DLあり】 | 2026-04-30 | 個人-128 | 個人 | Zenn | <https://zenn.dev/h4gi/articles/b4ec38d81e3ef4> | 2026-12-24 | MT-DS-12 |
