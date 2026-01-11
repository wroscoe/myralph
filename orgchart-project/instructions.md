# Create a D3.js Org Chart

Build an interactive organizational chart using D3.js.

## Requirements

1. Create an `index.html` with:
   - D3.js loaded from CDN
   - A container div for the chart
   - Basic styling

2. Create an `orgchart.js` with:
   - Sample org data (CEO, VPs, Directors, Managers structure)
   - A tree layout using D3's hierarchy
   - Nodes showing name and title
   - Curved links connecting parent to children
   - Zoom and pan functionality
   - Click to collapse/expand branches

3. Create a `styles.css` with:
   - Clean, professional node styling
   - Different colors for different levels
   - Hover effects on nodes
   - Smooth transitions for expand/collapse

## Sample Data Structure
```javascript
{
  name: "Jane Smith",
  title: "CEO",
  children: [
    {
      name: "John Doe",
      title: "VP Engineering",
      children: [...]
    },
    {
      name: "Sarah Johnson",
      title: "VP Sales",
      children: [...]
    }
  ]
}
```

## Expected Features
- Vertical tree layout (CEO at top)
- At least 3 levels deep with 8+ people total
- Smooth animations when expanding/collapsing
- Nodes show both name and title
- Responsive sizing

## To Test
Open `index.html` in a browser - the chart should render and be interactive.
