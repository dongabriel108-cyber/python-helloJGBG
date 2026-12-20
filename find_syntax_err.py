"""Find syntax error in app.js by checking for common patterns."""
with open('web/app.js', 'r', encoding='utf-8') as f:
    content = f.read()
lines = content.split('\n')

# Look for patterns that cause 'Unexpected token :'
# One common issue: arrow functions returning object literals without wrapping parens
# e.g., const fn = () => { key: value }  -- JS interprets { key: value } as a block with label

print("=== Checking for arrow functions returning objects without parens ===")
for i, line in enumerate(lines, 1):
    stripped = line.strip()
    # Check for => { at end of line (object literal without parens)
    if '=>' in stripped and '{' in stripped:
        # If there's an arrow that opens a block with a property-like syntax on the next line
        if stripped.endswith('{') and i < len(lines):
            next_line = lines[i].strip()
            # If next line starts with what looks like a property name followed by colon
            import re
            if re.match(r'^[a-zA-Z_$][a-zA-Z0-9_$]*\s*:', next_line):
                print(f"  POSSIBLE ISSUE at line {i}: {stripped}")
                print(f"    Next: {next_line}")

# Another pattern: obj literal as statement
print("\n=== Checking for standalone object literals ===")
for i, line in enumerate(lines, 1):
    stripped = line.strip()
    # Line starts with a string followed by colon (like a property)
    import re
    if re.match(r'^[a-zA-Z_$][a-zA-Z0-9_$]*\s*:', stripped):
        # Check context - is it inside an object literal or is it a label?
        # Count braces to determine context
        before = '\n'.join(lines[max(0,i-5):i])
        brace_count = 0
        for ch in before:
            if ch == '{': brace_count += 1
            elif ch == '}': brace_count -= 1
        if brace_count <= 0 and i > 1:
            print(f"  POSSIBLE STANDALONE PROPERTY at line {i}: {stripped}")
            # Show context
            for j in range(max(0,i-3), min(len(lines), i+2)):
                marker = '>' if j == i-1 else ' '
                print(f"  {marker} {j+1}: {lines[j].rstrip()}")

print("\n=== Checking const/fn declarations with object returns ===")
# Look for const x = () => {  followed by property: value
for i, line in enumerate(lines, 1):
    stripped = line.strip()
    if stripped == '{' and i > 1:
        prev = lines[i-2].strip() if i >= 2 else ''
        if '=>' in prev and prev.rstrip().endswith('{'):
            curr = stripped
            next_l = lines[i].strip() if i < len(lines) else ''
            import re
            if re.match(r'^[a-zA-Z_$][a-zA-Z0-9_$]*\s*:', next_l):
                print(f"  ARROW RETURNING OBJECT at line {i-1}: {prev}")
                print(f"    Line {i}: {curr}")
                print(f"    Line {i+1}: {next_l}")