// Read Go declarations from a git archive without building or executing the server.
package main

import (
	"archive/tar"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"io"
	"os"
	"reflect"
	"strconv"
	"strings"
)

func typeName(expr ast.Expr) string {
	switch t := expr.(type) {
	case *ast.Ident:
		return t.Name
	case *ast.SelectorExpr:
		return typeName(t.X) + "." + t.Sel.Name
	case *ast.StarExpr:
		return "*" + typeName(t.X)
	case *ast.ArrayType:
		if t.Len == nil {
			return "[]" + typeName(t.Elt)
		}
	case *ast.MapType:
		return "map[" + typeName(t.Key) + "]" + typeName(t.Value)
	}
	return fmt.Sprintf("unsupported:%T", expr)
}

func main() {
	decls := map[string]any{}
	reader := tar.NewReader(os.Stdin)
	for {
		h, err := reader.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			panic(err)
		}
		if !strings.HasSuffix(h.Name, ".go") || strings.HasSuffix(h.Name, "_test.go") {
			continue
		}
		file, err := parser.ParseFile(token.NewFileSet(), h.Name, reader, parser.SkipObjectResolution)
		if err != nil {
			panic(err)
		}
		for _, decl := range file.Decls {
			group, ok := decl.(*ast.GenDecl)
			if !ok || group.Tok != token.TYPE {
				continue
			}
			for _, spec := range group.Specs {
				t := spec.(*ast.TypeSpec)
				name := t.Name.Name
				if file.Name.Name == "upstream" {
					name = "upstream." + name
				}
				obj, ok := t.Type.(*ast.StructType)
				if !ok {
					decls[name] = typeName(t.Type)
					continue
				}
				fields := map[string]string{}
				for _, field := range obj.Fields.List {
					if len(field.Names) == 0 {
						base := typeName(field.Type)
						fields["+"+base] = base
						continue
					}
					if !field.Names[0].IsExported() {
						continue
					}
					key := ""
					if field.Tag != nil {
						tag, err := strconv.Unquote(field.Tag.Value)
						if err != nil {
							panic(err)
						}
						key, _, _ = strings.Cut(reflect.StructTag(tag).Get("json"), ",")
					}
					if key == "-" {
						continue
					}
					for _, id := range field.Names {
						if key == "" {
							fields[id.Name] = typeName(field.Type)
						} else {
							fields[key] = typeName(field.Type)
						}
					}
				}
				decls[name] = fields
			}
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(decls); err != nil {
		panic(err)
	}
}
