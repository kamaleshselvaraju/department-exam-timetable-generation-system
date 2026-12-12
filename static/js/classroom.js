function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

let selectedId = "";

window.onload = function () {

    loadRoom();

    document.getElementById("search")
        .addEventListener("keyup", searchClassroom);

};

// Load all classrooms
function loadRoom() {
    fetch("/get_room")
        .then(res => res.json())
        .then(data => {
            const table = data.map(r => `
                <tr data-record="${encodeURIComponent(JSON.stringify(r))}" style="cursor:pointer">
                    <td>${escapeHtml(r.room_number)}</td>
                    <td>${escapeHtml(r.room_name)}</td>
                    <td>${escapeHtml(r.room_type)}</td>
                    <td>${escapeHtml(r.capacity)}</td>
                </tr>`).join("");
            const target = document.getElementById("roomTable");
            target.innerHTML = table;
            target.querySelectorAll("tr[data-record]").forEach(row => row.addEventListener("click", () => {
                const r = JSON.parse(decodeURIComponent(row.dataset.record));
                selectRoom(r.room_id, r.room_number, r.room_name, r.room_type, r.capacity);
            }));
        })
        .catch(error => console.error("Classroom loading error:", error));
}

// Save
function saveRoom() {

    fetch("/add_room", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            room_number: document.getElementById("room_number").value,

            room_name: document.getElementById("room_name").value,

            room_type: document.getElementById("room_type").value,

            capacity: document.getElementById("capacity").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadRoom();

            clearForm();

        });

}

// Select
function selectRoom(id, number, name, type, capacity) {

    selectedId = id;

    document.getElementById("room_number").value = number;

    document.getElementById("room_name").value = name;

    document.getElementById("room_type").value = type;

    document.getElementById("capacity").value = capacity;

}

// Update
function updateRoom() {

    fetch("/update_room/" + selectedId, {

        method: "PUT",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            room_number: document.getElementById("room_number").value,

            room_name: document.getElementById("room_name").value,

            room_type: document.getElementById("room_type").value,

            capacity: document.getElementById("capacity").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadRoom();

            clearForm();

        });

}

// Delete
function deleteRoom() {

    fetch("/delete_room/" + selectedId, {

        method: "DELETE"

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadRoom();

            clearForm();

        });

}

//=========================================
// Search Classroom
//=========================================

function searchClassroom() {

    let value =
        document.getElementById("search")
            .value
            .toLowerCase()
            .trim();

    let rows =
        document.querySelectorAll("#roomTable tr");

    rows.forEach(function (row) {

        let text =
            row.innerText.toLowerCase();

        row.style.display =
            text.includes(value)
                ? ""
                : "none";

    });

}

// Clear
function clearForm() {

    selectedId = "";

    document.getElementById("room_number").value = "";

    document.getElementById("room_name").value = "";

    document.getElementById("room_type").selectedIndex = 0;

    document.getElementById("capacity").value = "";

}