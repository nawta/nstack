def unique_items(values):
    output = []
    for value in values:
        if value not in output:
            output.append(value)
    return output
