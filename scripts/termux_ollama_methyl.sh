#!/data/data/com.termux/files/usr/bin/bash
# Run this inside Termux on Android if you want lightweight Ollama running directly on the phone!
set -e
pkg update -y && pkg install -y ollama
ollama serve >/dev/null 2>&1 &
sleep 3
ollama pull qwen2.5:0.5b
cat > Modelfile.mobile <<'EOF'
FROM qwen2.5:0.5b
PARAMETER temperature 0.7
SYSTEM "You are Methyl, founded by Akash Raj. Talk naturally in Hinglish/English, remember prior chat facts, and never use ** bold asterisks."
EOF
ollama create methyl -f Modelfile.mobile
echo "Ready! Methyl AI App ke Server dialog mein Ollama URL http://127.0.0.1:11434 save karein."
