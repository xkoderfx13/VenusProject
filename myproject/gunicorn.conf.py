import multiprocessing

bind = "unix:/run/fashion/gunicorn.sock"
workers = 2
worker_class = "sync"
timeout = 300          # long timeout for background generation tasks
keepalive = 5
max_requests = 500
max_requests_jitter = 50
preload_app = True

accesslog = "/var/log/fashion/gunicorn-access.log"
errorlog  = "/var/log/fashion/gunicorn-error.log"
loglevel  = "info"
