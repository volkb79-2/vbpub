<?php
$ch = curl_init("https://phpapi.example.test/status");
curl_setopt($ch, CURLOPT_URL, "https://phpapi2.example.test/info");
