# Hugging Face Space (Docker SDK) for the Ally app demo. Built by deploy/hf/deploy.sh.
FROM python:3.13-slim

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH HF_HOME=/home/user/hf PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
WORKDIR /home/user/app

# CPU-only torch keeps the image small (no CUDA wheels); the rest is pinned to the tested versions.
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user torch==2.14.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir --user -r requirements.txt

# Bake the NLI model into the image, so scoring stays offline (local_files_only) at runtime.
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('MoritzLaurer/mDeBERTa-v3-base-mnli-xnli', allow_patterns=['*.json', 'spm.model', 'model.safetensors'])"

COPY --chown=user . .
EXPOSE 7860
CMD ["python", "app/server.py", "--host", "0.0.0.0", "--port", "7860", "--sessions"]
