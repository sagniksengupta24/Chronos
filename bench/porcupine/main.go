// Cross-check all 3^4 read/write value assignments at four fixed intervals.
package main

import (
	"encoding/json"
	"fmt"
	"github.com/anishathalye/porcupine"
	"os"
	"os/exec"
	"path/filepath"
)

type Input struct {
	Write bool
	Value int
}

func must(err error) {
	if err != nil {
		panic(err)
	}
}
func main() {
	if len(os.Args) != 2 {
		panic("provide the Chronos executable path")
	}
	dir, err := os.MkdirTemp("", "chronos-check")
	must(err)
	defer os.RemoveAll(dir)
	file := filepath.Join(dir, "history.json")
	reg := porcupine.Model{
		Init: func() interface{} { return 0 },
		Step: func(state, input, output interface{}) (bool, interface{}) {
			x := input.(Input)
			if x.Write {
				return true, x.Value
			}
			return state == output, state
		}}
	valid := 0
	for test := 0; test < 81; test++ {
		calls := []map[string]interface{}{}
		ops := []porcupine.Operation{}
		n := test
		for i, t := range [][2]int64{{0, 3}, {1, 2}, {2, 4}, {5, 6}} {
			value := n % 3
			n /= 3
			kind := "read"
			if i%2 == 0 {
				kind = "write"
			}
			calls = append(calls, map[string]interface{}{"op": kind, "start": t[0], "end": t[1], "value": value})
			ops = append(ops, porcupine.Operation{ClientId: i, Input: Input{i%2 == 0, value}, Output: value, Call: t[0], Return: t[1]})
		}
		data, err := json.Marshal(map[string]interface{}{"initial": 0, "calls": calls})
		must(err)
		must(os.WriteFile(file, data, 0600))
		expected := porcupine.CheckOperations(reg, ops)
		out, err := exec.Command(os.Args[1], "--json", "history", file).Output()
		if err != nil {
			e, ok := err.(*exec.ExitError)
			if !ok || e.ExitCode() != 1 {
				panic(err)
			}
		}
		var result struct{ Status string }
		must(json.Unmarshal(out, &result))
		if (result.Status == "linearizable") != expected || (result.Status == "violation") == expected {
			panic(string(data))
		}
		if expected {
			valid++
		}
	}
	fmt.Printf("{\"matched\":81,\"linearizable\":%d,\"violations\":%d}\n", valid, 81-valid)
}
