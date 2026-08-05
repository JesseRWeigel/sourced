# Grid storage in 2024

Battery storage capacity in the United States reached 26 gigawatts by the end of
2024[^eia], roughly double the 13 gigawatts installed two years earlier[^eia].

Lithium iron phosphate cells now account for the majority of new grid installations, and
their pack-level cost fell below $100 per kilowatt hour during the year.

The longest-duration project commissioned in 2024 stores 8 hours of output, according to
[the department's storage tracker](https://www.energy.gov/storage-tracker-2024).

The tracker is fetched like this, and the URL in the sample is an example rather than a source:

```
curl https://www.energy.gov/storage-tracker-2024 -o tracker.json
```

Suppose a utility wanted 4 hours of coverage; the arithmetic would be different.

[^eia]: US Energy Information Administration, Battery Storage in the United States, 2024.
