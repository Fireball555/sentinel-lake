# Findings

## Most root shells were not attacks

169 connections in the training data opened a root shell. The first version of
this project called all of them successful break-ins. That was wrong: 137 were
normal traffic and only 32 were attacks. Administrators open root shells too. An
alert on `root_shell = 1` alone would be a false alarm about four times in five.

## Rules do not carry over to new attacks

The SYN flood rule caught 83% of those attacks in the training data and 31% in
the test data. Password guessing fell from 98% to 38%. The rules describe how the
attacks looked in one set of traffic, and the test set behaves differently.

The ICMP flood rule held up, at 99% on both. That attack looks the same each time.

## A high score can hide a useless rule

An earlier port-scan query picked rows where the label already said "portsweep".
It could never be wrong, because it was reading the answer. Real traffic has no
label column, so the rules here are not allowed to use it.

## Common is not the same as dangerous

Neptune, a SYN flood, is 41,214 of the 125,973 training connections. Buffer
overflow, which can give an attacker control of the machine, is 30. A system
judged on overall accuracy could miss every buffer overflow and still look good.

## One wrong letter case gives a confident wrong answer

The first prompt told the model that protocols are written `TCP`. The data says
`tcp`. A query for `'TCP'` runs without an error and returns 0. That is why the
project now checks answers against hand-written SQL, not just whether the SQL ran.

## A question the data cannot answer still gets an answer

Asked "How many rows are in the users table?", the model wrote
`SELECT COUNT(*) FROM network_logs` and the app showed 125,973. There is no
users table. The SQL was safe, so the guard let it through, and the number
looked real. Of 5 such questions, the model declined none. It now may reply
`NOT_ANSWERABLE`, and declines all 5, but that was tested on the same 5
questions it was written for.
