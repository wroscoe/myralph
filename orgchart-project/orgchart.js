// Organizational chart data structure
const orgData = {
    name: "Jane Smith",
    title: "CEO",
    children: [
        {
            name: "John Doe",
            title: "VP Engineering",
            children: [
                {
                    name: "Alice Johnson",
                    title: "Director of Development",
                    children: [
                        {
                            name: "Bob Wilson",
                            title: "Senior Engineering Manager"
                        },
                        {
                            name: "Carol Davis",
                            title: "QA Manager"
                        }
                    ]
                },
                {
                    name: "David Brown",
                    title: "Director of Infrastructure",
                    children: [
                        {
                            name: "Eva Martinez",
                            title: "DevOps Manager"
                        }
                    ]
                }
            ]
        },
        {
            name: "Sarah Johnson",
            title: "VP Sales",
            children: [
                {
                    name: "Michael Chen",
                    title: "Director of Sales",
                    children: [
                        {
                            name: "Lisa Rodriguez",
                            title: "Sales Manager - East"
                        },
                        {
                            name: "Tom Anderson",
                            title: "Sales Manager - West"
                        }
                    ]
                }
            ]
        },
        {
            name: "Robert Taylor",
            title: "VP Marketing",
            children: [
                {
                    name: "Jennifer Lee",
                    title: "Director of Digital Marketing",
                    children: [
                        {
                            name: "Kevin Zhang",
                            title: "Content Marketing Manager"
                        }
                    ]
                }
            ]
        }
    ]
};

// Chart configuration
const config = {
    width: window.innerWidth,
    height: window.innerHeight - 80, // Account for header
    margin: { top: 40, right: 40, bottom: 40, left: 40 },
    nodeWidth: 180,
    nodeHeight: 60,
    horizontalSeparation: 220,
    verticalSeparation: 100
};

// Global variables
let svg, g, tree, root, duration = 750;

// Initialize the chart when DOM is loaded
document.addEventListener('DOMContentLoaded', function() {
    initChart();
});

function initChart() {
    // Clear any existing chart
    d3.select("#chart").selectAll("*").remove();

    // Create SVG
    svg = d3.select("#chart")
        .append("svg")
        .attr("width", config.width)
        .attr("height", config.height);

    // Create main group for zoom/pan
    g = svg.append("g")
        .attr("class", "chart-group");

    // Setup zoom behavior
    const zoom = d3.zoom()
        .scaleExtent([0.3, 3])
        .on("zoom", function(event) {
            g.attr("transform", event.transform);
        });

    svg.call(zoom);

    // Create tree layout
    tree = d3.tree()
        .size([config.width - config.margin.left - config.margin.right,
               config.height - config.margin.top - config.margin.bottom])
        .separation((a, b) => {
            return a.parent === b.parent ? 1.2 : 1.5;
        });

    // Create hierarchy
    root = d3.hierarchy(orgData);
    root.x0 = config.width / 2;
    root.y0 = 0;

    // Initially collapse children beyond level 1
    root.children.forEach(collapse);

    // Initial render
    update(root);

    // Center the chart
    centerChart();

    // Handle window resize
    window.addEventListener('resize', handleResize);
}

function collapse(d) {
    if (d.children) {
        d._children = d.children;
        d._children.forEach(collapse);
        d.children = null;
    }
}

function centerChart() {
    const bounds = g.node().getBBox();
    const parent = g.node().parentElement;
    const fullWidth = parent.clientWidth || parent.parentNode.clientWidth;
    const fullHeight = parent.clientHeight || parent.parentNode.clientHeight;
    const width = bounds.width;
    const height = bounds.height;
    const midX = bounds.x + width / 2;
    const midY = bounds.y + height / 2;

    if (width === 0 || height === 0) return; // nothing to fit

    const scale = 0.8 / Math.max(width / fullWidth, height / fullHeight);
    const translate = [fullWidth / 2 - scale * midX, fullHeight / 2 - scale * midY];

    svg.transition()
        .duration(750)
        .call(
            svg.transition().duration(750).call(
                d3.zoom().transform,
                d3.zoomIdentity.translate(translate[0], translate[1]).scale(scale)
            )
        );
}

function update(source) {
    // Compute the new tree layout
    const treeData = tree(root);
    const nodes = treeData.descendants();
    const links = treeData.descendants().slice(1);

    // Normalize for fixed-depth
    nodes.forEach(d => {
        d.y = d.depth * config.verticalSeparation;
    });

    // Update nodes
    updateNodes(nodes, source);

    // Update links
    updateLinks(links, source);

    // Store the old positions for transition
    nodes.forEach(d => {
        d.x0 = d.x;
        d.y0 = d.y;
    });
}

function updateNodes(nodes, source) {
    // DATA JOIN - Join new data with old elements
    const node = g.selectAll("g.node")
        .data(nodes, d => d.id || (d.id = ++i));

    // ENTER - Create new elements as needed
    const nodeEnter = node.enter().append("g")
        .attr("class", d => `node level-${d.depth}`)
        .attr("transform", d => `translate(${source.x0},${source.y0})`)
        .on("click", click);

    // Add rectangle for each node
    nodeEnter.append("rect")
        .attr("width", config.nodeWidth)
        .attr("height", config.nodeHeight)
        .attr("x", -config.nodeWidth / 2)
        .attr("y", -config.nodeHeight / 2)
        .style("opacity", 0);

    // Add name text
    nodeEnter.append("text")
        .attr("class", "name-text")
        .attr("dy", "-0.3em")
        .text(d => d.data.name)
        .style("opacity", 0);

    // Add title text
    nodeEnter.append("text")
        .attr("class", "title-text")
        .attr("dy", "1.2em")
        .text(d => d.data.title)
        .style("opacity", 0);

    // Add expand/collapse button for nodes with children
    const buttonGroup = nodeEnter.filter(d => d._children || d.children)
        .append("g")
        .attr("class", "expand-button-group")
        .attr("transform", `translate(0, ${config.nodeHeight / 2 + 15})`);

    buttonGroup.append("circle")
        .attr("class", "expand-button")
        .attr("r", 12);

    buttonGroup.append("text")
        .attr("class", "expand-button-text")
        .attr("dy", "0.3em")
        .text(d => d.children ? "−" : "+");

    // UPDATE - Update existing elements
    const nodeUpdate = nodeEnter.merge(node);

    // Transition nodes to their new position
    nodeUpdate.transition()
        .duration(duration)
        .attr("transform", d => `translate(${d.x},${d.y})`);

    nodeUpdate.select("rect")
        .transition()
        .duration(duration)
        .style("opacity", 1);

    nodeUpdate.select(".name-text")
        .transition()
        .duration(duration)
        .style("opacity", 1);

    nodeUpdate.select(".title-text")
        .transition()
        .duration(duration)
        .style("opacity", 1);

    nodeUpdate.select(".expand-button-text")
        .text(d => d.children ? "−" : "+");

    // EXIT - Remove any exiting nodes
    const nodeExit = node.exit().transition()
        .duration(duration)
        .attr("transform", d => `translate(${source.x},${source.y})`)
        .style("opacity", 0)
        .remove();

    nodeExit.select("rect")
        .style("opacity", 0);

    nodeExit.select("text")
        .style("opacity", 0);
}

function updateLinks(links, source) {
    // Create link path generator
    const linkPath = d3.linkVertical()
        .x(d => d.x)
        .y(d => d.y);

    // DATA JOIN
    const link = g.selectAll("path.link")
        .data(links, d => d.id);

    // ENTER
    const linkEnter = link.enter().insert("path", "g")
        .attr("class", "link")
        .attr("d", d => {
            const o = { x: source.x0, y: source.y0 };
            return linkPath({ source: o, target: o });
        })
        .style("opacity", 0);

    // UPDATE
    const linkUpdate = linkEnter.merge(link);

    linkUpdate.transition()
        .duration(duration)
        .attr("d", d => linkPath({ source: d.parent, target: d }))
        .style("opacity", 1);

    // EXIT
    link.exit().transition()
        .duration(duration)
        .attr("d", d => {
            const o = { x: source.x, y: source.y };
            return linkPath({ source: o, target: o });
        })
        .style("opacity", 0)
        .remove();
}

// Click handler for expand/collapse
function click(event, d) {
    if (d.children) {
        d._children = d.children;
        d.children = null;
    } else if (d._children) {
        d.children = d._children;
        d._children = null;
    }
    update(d);
}

// Handle window resize
function handleResize() {
    config.width = window.innerWidth;
    config.height = window.innerHeight - 80;

    svg.attr("width", config.width)
       .attr("height", config.height);

    tree.size([config.width - config.margin.left - config.margin.right,
               config.height - config.margin.top - config.margin.bottom]);

    update(root);
}

// Counter for unique node IDs
let i = 0;