# start server in background
venv/bin/python3 run_test_server.py > server.log 2>&1 &
SERVER_PID=$!
sleep 5 # wait for server to start

# run curl
curl -s -X POST "http://127.0.0.1:8001/quiz/process-pdf" \
  -H "Authorization: Bearer development" \
  -F "file=@1_current_affairs.pdf" \
  -F "language=English" > curl_output.txt

# kill server
kill $SERVER_PID

# show logs
echo "CURL OUTPUT:"
cat curl_output.txt
echo -e "\nSERVER LOG:"
cat server.log
