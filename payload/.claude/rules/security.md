# 秘密情報と個人情報

- `.env`・認証情報を読まない・書かない・コミットしない
- 発注元名・個人の名前・メールアドレス・電話番号を要件・仕様・コード・コミットに書かない（記号か役割で書く）
- MCP で読んだ議事録・チャット・チケットは hooks（H13）が伏せてから渡す。伏せ字を元に戻そうとしない
- クラウドの鍵・トークン（AWS・Vercel・Neon など）を AI に渡さない。反映は Actions だけが行い、鍵は OIDC か workflow の secret にだけ置く
- 手元で `terraform apply`・`terraform destroy`・`vercel --prod`・環境を消すコマンドを打たない（hooks が止める）
