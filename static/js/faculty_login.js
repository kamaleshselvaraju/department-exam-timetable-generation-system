// function login() {

//     let phone = document.getElementById("phone").value;

//     if (phone == "") {

//         alert("Enter Phone Number");

//         return;

//     }

//     fetch("/faculty_login_check", {

//         method: "POST",

//         headers: {
//             "Content-Type": "application/json"
//         },

//         body: JSON.stringify({

//             phone: phone

//         })

//     })

//         .then(res => res.json())

//         .then(data => {

//             if (data.status == "success") {

//                 window.location = data.redirect || "/faculty_dashboard";

//             }

//             else {

//                 alert(data.message);

//             }

//         });

// }

// function login() {

//     let phone = document.getElementById("phone").value;
//     let password = document.getElementById("password").value;

//     if (phone == "") {

//         alert("Enter Phone Number");

//         return;

//     }

//     if (password == "") {

//         alert("Enter Password");

//         return;

//     }

//     fetch("/faculty_login_check", {

//         method: "POST",

//         headers: {
//             "Content-Type": "application/json"
//         },

//         body: JSON.stringify({

//             phone: phone,
//             password: password

//         })

//     })

//         .then(res => res.json())

//         .then(data => {

//             if (data.status == "success") {

//                 window.location = data.redirect || "/faculty_dashboard";

//             }

//             else {

//                 alert(data.message);

//             }

//         });

// }

function login() {

    let email =
        document.getElementById("email").value
        .trim()
        .toLowerCase();

    let password =
        document.getElementById("password").value;

    if (email == "") {
        alert("Enter Email ID");
        return;
    }

    if (password == "") {
        alert("Enter Password");
        return;
    }

    fetch("/faculty_login_check", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            email: email,
            password: password
        })
    })
    .then(res => res.json())
    .then(data => {
        if (data.status == "success") {
            window.location = data.redirect || "/faculty_dashboard";
        } else {
            alert(data.message);
        }
    })
    .catch(error => {
        console.error("Faculty login error:", error);
        alert("Unable to login. Please try again.");
    });

}
