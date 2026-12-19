$ErrorActionPreference = 'Stop'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NOPRUNE = 'true'
if (Test-Path -LiteralPath 'D:\.ollama\models\manifests\registry.ollama.ai\library\mistral\7b-instruct') {
    $env:OLLAMA_MODELS = 'D:\.ollama\models'
}
ollama.exe serve
